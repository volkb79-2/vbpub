# Design guide

This document records why the scaffold has its current boundaries. User-facing behavior and adoption steps are in the [README](../README.md#what-this-project-is-for) and [consumer guide](CONSUMERS.md#validate-the-stack-offline).

## Why a separate root and edge-owned hostname

`wp-aio` is an independent CIU root so its generated identity, local secrets, and lifecycle state do not inherit another project's stack identity. The root does not auto-connect to the public network: the Compose template attaches only the WordPress web service to the external network, leaving MariaDB private.

The public edge is already a separate host service. Keeping TLS termination there avoids publishing a second listener or maintaining certificates inside the application stack. The router and service names use the stable `<stack>-<service>` form required by the edge; the hostname is derived from `PUBLIC_FQDN` and validated by the `pre_compose` hook on every `ciu up` (and by `ciu check`), before Compose renders the template.

## Why a multi-domain rule OR-joins single-parameter `Host`s

Traefik's `Host` takes **exactly one parameter**: ``Host(`a`, `b`)`` is rejected with
"unexpected number of parameters; got 2, expected one of [1]". A rule that fails to parse
**discards the whole router**, so a two-domain set did not degrade — it took the canonical
host down with it and answered 404 on every name. Measured on a throwaway edge on
2026-12-17: ``Host(`a`, `b`)`` was dead on `a` and `b` and 404 on an unlisted host, with
parse errors in the log; the OR-joined ``Host(`a`) || Host(`b`)`` served `a` and `b` and
404 on the unlisted host, with 0 parse errors. The template therefore builds one
``Host(`h`)`` per published domain — the applied allowlist in operator order (its
first entry is the canonical), whitespace trimmed, duplicates and empty entries
skipped — and joins them with ` || `. A single published domain still renders exactly
``Host(`x`)``: no trailing ` || ` and no parentheses. With no configured set the
published domain is the stack's own default host.

A configured set **replaces** the default host rather than extending it. Publishing
both was the hosted-admin trap: after `configure --domain new.example` the drop-in
allowlist held only `new.example`, while the edge still routed
`wp-aio.<PUBLIC_FQDN>` — the one host that did resolve — and the stored canonical
sent that request on to a name with no DNS yet. One set, one rule, one allowlist;
`bootstrap.sh configure` warns that the default host stops routing, and it is
published again only by a set that names it.

**Never add a router-level `tls` label, in either spelling.** This is the one label mistake that
has already cost a live site, so it is stated as a rule rather than left to the paragraph below.
The edge's `websecure` entrypoint carries `tls: {certResolver: <resolver>}`, and that entrypoint
default is what issues a certificate for each `Host()` a router declares. A router-level `tls`
block **replaces** that default instead of merging with it, so it drops the resolver: the edge
requests no certificate for the router's hosts, and its `sniStrict` option then rejects every
handshake for them with `alert 112 unrecognized name`. Adding `tls: "true"` to "fix" a missing
certificate is therefore the **cause** of that symptom, not the cure — measured on a live
instance, where removing only that label had a two-name certificate issued within ~20 s with no
other change and no edge restart. `tests/test_project.py` enforces this structurally, including
the sub-key spelling (`...routers.<name>.tls.options`) that a `tls=` text match cannot see. The
same rule, written for the edge's consumers, is in tls-edge's `docs/CONSUMERS.md`.

Route and certificate are independent facts here, and only route is engineered. With the OR
form a certificate failure for a second, un-resolvable domain does not kill the router: it
kept answering on both hosts while ACME errored for the unresolvable one (measured 2026-12-17).
**Documented limit, not a promise of TLS:** a domain whose DNS does not reach the edge gets
no certificate for that name. Nothing in this stack requests, obtains or stores a certificate;
the edge owns TLS, so no cert directive, resolver label or `tls:` block is added here.
Rejected alternative: one bundled SAN certificate for the whole set — what the invalid
single-parameter form made traefik attempt, and it fails entirely when one name in the set
cannot be resolved.

## Why content and site identity remain separate

The runtime should accept an empty site and content from either official WXR or salvage tooling. The import workflow IS this stack: `init --export` installs and imports a WXR, `init --restore` imports a full-site archive, and `configure` rewrites the content's URLs. What stays out of the shared Compose template is the *site's identity* -- its original domains, slugs and URLs are data, supplied by the operator through `--export`, `--restore` or `--domain`. The persistent database and WordPress volumes preserve content without prescribing how it arrived.

A later original-domain cutover is an explicit routing and DNS decision. Silently embedding an export's former domain in the stack would make the project non-generic and could misroute an unrelated site.

## Image-managed salts and forwarded scheme

When the pinned WordPress image initializes a site without `wp-config.php` and receives WordPress environment settings, its entrypoint copies `wp-config-docker.php` and replaces each `put your unique phrase here` salt placeholder with a digest derived from random bytes. The scaffold therefore does not supply shared salts. The generated keys persist in `wp-config.php` inside the persisted WordPress data volume; rotating them is an operation on that file within the volume, not an image or Compose update.

The image's `wp-config-docker.php` sets `$_SERVER['HTTPS']` when `HTTP_X_FORWARDED_PROTO` contains `https`. This documents the image-side behavior only: it does not prove that the deployed edge forwards the header. Host-side HTTPS WAS measured on 2026-12-17 -- the canonical host answered 200 over real TLS -- so general end-to-end HTTPS is no longer an open question. The remaining unknown is a **fresh** issuance for a two-name router (see below), not whether HTTPS works.

## Why two URL mechanisms coexist

WordPress stores exactly **one** `home`/`siteurl` pair, and an imported WXR carries **absolute** URLs inside post bodies (`http://old-host/2019/06/...`). One mechanism cannot cover both facts, so the stack uses two, and each has a job the other cannot do:

| mechanism | what it fixes | what it cannot do |
|---|---|---|
| `wp search-replace` (stored data → canonical) | `home`/`siteurl` and absolute URLs already written into rows | make *several* domains serve correct URLs at the same time: the rows can hold only one origin |
| mu-plugin drop-in (per-request `HTTP_HOST` → `WP_HOME`/`WP_SITEURL`) | one database answering several allowlisted domains | rewrite anything stored: filtering the option at read time never touches a post body |

The drop-in derives URLs **only** for the hosts in its embedded allowlist; any other `Host` keeps the stored canonical value. That is the Host-injection guard: without it, a forged `Host` header would make WordPress emit password-reset links and cached pages pointing at an attacker's domain. The allowlist is generated on the host (`hooks/wordpress_urls.py`) from the operator's validated `--domain` set and copied into the volume by the `configure` one-shot, because the volume is not host-writable and PHP is what runs at request time. Stored `home`/`siteurl` stay canonical, so a site with no drop-in still behaves.

Content outside the WordPress database is not covered by either WordPress mechanism: a static `httpdocs`/`public_html` tree (or another non-WordPress site) placed on a stack that serves arbitrary content keeps absolute links to its original domain unless they are converted. The generic `scripts/httpdocs-relink/` helper in the vbpub repository root handles that file-side work: it rewrites ordinary own-host links to root-relative paths so the tree works under any domain, reports domain-bound canonical/og:url/JSON-LD/sitemap/robots references for `--new-domain`, leaves third-party origins untouched, and never auto-rewrites `.htaccess`/server-config host rules (those are reported for manual regeneration). It does not read databases, so WordPress rows still use `wp search-replace` as described above.

The cutover also cleans up a **dropped** domain. A set can shrink (`configure --domain a` after `configure --domain a --domain b`), and content written while `b` was published still contains `https://b/...`; `b` stops routing, so those pages would link to a dead host while the receipt still said `ok`. `bootstrap.sh` therefore reads the set the previous successful configure **applied** from `domains.env` and hands it to the job as `WP_AIO_PREVIOUS_HOSTS`; every host in it that is not in the new set is rewritten to the new canonical like any other stale origin. The receipt's count is `REWRITE_TARGETS` — the origins this run targeted, not a changed-row total, because `wp search-replace` is not asked for one.

## Why `--restore` is a separate route from `--export`

An official WXR is **content only**: it carries posts, pages and terms, and no site options, no
themes, no plugins and no uploads. It cannot make an instance "like it was on the original site"
(and a measured export could not restore the theme at all). A full-site archive from All-in-One
WP Migration carries the database, the theme PHP, the plugins and the uploads. The two inputs
therefore have two contracts, and the wrapper refuses them together: one input, one route.

A restore deliberately does **not** install WordPress first. The imported database *is* the site:
`wp core install` would add a second set of tables and a second admin the original site never had,
so the archive's own users are the administrators (`ADMIN=archive`) and the CIU-generated
installer password, which that site never used, is not reported as a credential for it. The
receipt says `IMPORTED=no` (this is not a WXR import) and `RESTORED=yes`.

Rejected alternative: inferring the kind from the file extension. It is a name, not a fact -- a
renamed archive or a `.wpress` that is really XML would silently take the wrong route. The wrapper
reads the first bytes instead (a `.wpress` begins with its `package.json` record at offset 0, a
WXR begins with XML) and the one-shot checks the header again.

**The format is measured, not documented.** The widely cited 437-byte header does not describe
this producer's archive: it desynchronises after the first record, which then looks like
`index.php` seventy-two times. The measured header is 4377 bytes with absolute offsets (there is a
2-byte gap between `mtime` and `path`), a 255-byte file name, a 4079-byte **path** relative to
`wp-content`, nine zero bytes, an eight-hex-digit CRC32, then the payload. The path field is
mandatory: names alone are not unique, so ignoring it makes `themes/a/style.css` and
`themes/b/style.css` (and a theme's own `package.json`) collide. The archive ends with one more
4377-byte block whose name is empty and whose size field is the archive's own length. Only the
ROOT `package.json` (the manifest) and `./database.sql` are metadata: everything else, including a
theme's `package.json`, is content.

The reader is POSIX shell (`tail -c` + `head -c`), not PHP. The container has PHP, but the gate
(`tester-unified`) does not -- and an implementation whose only oracle can never run is not
tested at all. The tests build a synthetic archive in the measured layout, so a reader that used
437 bytes or ignored the path would fail them.

**The prefix rewrite happens before `wp db import`.** The dump replaces the origin prefix with the
literal `SERVMASK_PREFIX`, which stands in for the prefix *without* its trailing underscore
(`SERVMASK_PREFIX_commentmeta` is table `<prefix>commentmeta`). The site's own `$table_prefix` is
read from `wp-config.php`, its trailing underscore dropped, and the text rewritten; `wp core
is-installed` afterwards is what proves the imported tables and `wp-config.php` agree. A dump that
embedded the placeholder inside a PHP-serialized string is refused instead: a plain text rewrite
would leave a stale `s:<length>:` prefix and corrupt the row. (The measured archive has no such
occurrence; the guard exists because the failure would be silent.) The stored origin is then
rewritten to the canonical host through the **same** `rewrite_origin` the WXR import uses, so the
protocol-relative fix from the `www.` cutover cannot drift into a second copy.

**The theme is a flag, never a silent choice.** The measured archive contradicts itself: the theme
PHP files are in the archive, `theme_mods_<theme>` is in the database, and the archive's own
options say `template=''`, `stylesheet=''`, `active_plugins='a:0:{}'`. Rewriting those values on
every restore would be a silent repair of the operator's own backup; leaving them unreported would
hide that the site has no active theme. So the default keeps the dump's values and the receipt says
`THEME_SOURCE=repair` (an empty value is reported empty), while `--theme-from-package` applies the
`Template`/`Stylesheet` from `package.json` and reports `THEME_SOURCE=archive`. `PLUGINS` is the
count of the `Plugins` **array** -- the measured manifest has the key twice, once as the plugins
directory (a string) and once as the list.

**Free space is checked before anything is written.** The margin is a whole percentage of the
archive's own size, owned by `bootstrap.env` (`WP_AIO_RESTORE_SPACE_MARGIN`), and the one-shot
refuses rather than half-writing a site. The template carries no default for it: an unset value
makes the job refuse, so a rendering harness that predates the option can never invent a number
that disagrees with the shipped config.

## Why the site must not be reachable before it is installed

On a fresh volume the hostname serves `/wp-admin/install.php`, and WordPress makes the visitor who
completes that form its administrator. Whoever reaches the site first therefore owns it, and a
public host is claimed within minutes of resolving. **The stack must not be reachable until a site
exists.** This hazard is the reason `init` publishes nothing (see the next section for the
mechanism), not a side effect of it.

An install that fails or never runs leaves no route to the site, so the failure is **closed, not
open**: there is nothing to claim because there is nothing to reach.

An edge guard was considered and rejected. `basicAuth` or an IP allowlist on the edge's router
would not need a code change here, but it fails on three counts: it keeps a second credential in
the edge's own configuration, it protects the installer *form* rather than the ability to become
the administrator (so any bypass of the guard re-opens the takeover), and it would have to be
switched off again afterwards by a step the edge does not own and cannot verify. The guard belongs
where the fact is — in whether a route exists at all — so no credential and no timed exception is
needed.

## Why the modes are an overlay plus a one-shot job

`[deploy.modes.*]` (CIU-249 carve (a)) chooses a *template set*, so a mode can add a Compose service but cannot remove one and cannot remove a label: Compose merges labels and service lists instead of replacing them. "Publish nothing during `init`" therefore cannot be done from the overlay — the mode branch lives in `ciu.compose.yml.j2`, where **only** `ciu.mode.name == 'normal'` publishes: `init` and `configure` both render `wordpress` with **no** traefik label and **without** the ingress network. `configure` is private for the same reason as `init` — a publication issued before its one-shot has proved the cutover exposes an uninstalled or half-rewritten site — so `bootstrap.sh configure` runs the normal `ciu up` only after the configure receipt says `ok`. An unlabeled container that still joined the ingress network would be at the mercy of the edge's `exposedByDefault` setting, which is not ours to control.

The WordPress work itself runs as a one-shot Compose service (`wp-cli-init` / `wp-cli-configure`) instead of a host-side `docker run`, because a bare run needs three measured facts at once — the stack network, the WordPress volume, and `--user 33:33` (the Alpine cli image is UID 82 while the volume is Debian UID 33) — plus the database environment, without which `wp core is-installed` cannot even reach the database. Declaring all of that in Compose makes it reviewable and reproducible.

Two consequences the design accepts: `docker compose up -d` returns before the one-shot finishes, and CIU-249 carve (a) has no postcondition ("the install succeeded"). So the job writes a key/value **receipt** into `.ciu/wp-aio/run/`, and `bootstrap.sh` waits for it and refuses to report success without it. A failed import, a missing importer plugin, a job that never started, and a re-run all end as a non-`ok` receipt (or no receipt at all, which the wrapper cannot mistake for one): the hook writes `STATUS=failed` before exiting, the wrapper turns anything but `ok` into a failure, and `status` reports that same receipt. `init --export` on an installed site therefore writes a `failed` receipt instead of a no-op `ok`, because a second import is not performed and the retry must not look like it was. The applied domain set is subject to the same rule: `bootstrap.sh configure` records it only after the job's configure receipt says `ok`.

## Fresh-volume bring-up needs FOWNER + DAC_OVERRIDE, and the import job needs its own egress bridge
The `wordpress` image runs as root and its entrypoint `tar --owner=33 --group=33` into
`/var/www/html`, so root chowns the copy away from itself and then chmods and reads it. On an
EMPTY volume the shipped cap set logged **3715** "Operation not permitted" (the chmods) and
**3715** "Permission denied", left everything 0600 with no `wp-config`, and the container never
turned healthy; `+CAP_FOWNER` alone left one 0600 `wp-config` root could not read;
`+CAP_FOWNER +CAP_DAC_OVERRIDE` logged **0/0**, wrote `wp-config` 0644 and served HTTP 302. An
already-installed volume needs neither, which is why the defect only shows on the first `up`
from an empty volume. Rejected alternative: running the service as `33:33` also works, but
Apache then cannot write its pid into the root-owned `/run/apache2` tmpfs — more surgery than
two caps.

`wp-cli-init` installs `wordpress-importer`, which the pinned cli image does not bundle, so the
job must reach `downloads.wordpress.org`; `private` is `internal: true` and has no egress. The
job therefore joins `private` plus a project-owned, non-internal `bootstrap_egress` bridge
(measured from one dual-attached container: HTTP 302 from the registry AND `db:3306` reachable).
The bridge is declared only in the `init` render and belongs to the JOB alone: `db` and
`wordpress` stay on `private`, `wp-cli-configure` needs no egress, and the job never joins
`ingress_public` — publishing is a label fact, and a DB-adjacent installer has no business on
the edge's shared network.

## Why the receipt drop box is a sticky world-writable directory

The one-shot runs as UID 33 and the checkout is owned by the invoking user, so a host-owned directory is not writable by the job — and a host-owned 0600 *secret* file must never be readable by it either. `.ciu/wp-aio/run/` is therefore a **drop box**: mode 1777 inside the already-0700 `.ciu/` tree, holding only container-written receipts and logs (0644) and the generated drop-in (public code, 0644). The sticky bit keeps a *different* uid from replacing or removing another user's file; it does not separate the two one-shots from each other, because both run as UID 33. What separates them is the per-mode file name (`init.receipt` / `configure.receipt`) and the `MODE=` field inside each receipt. No credential goes there: the admin password stays a CIU secret at `.ciu/secrets/wp_aio/admin_password` (0600), written by CIU, never by a container.

## Why `repeat` is declared but not relied on

`[deploy.modes.init] repeat = "refuse"` states the intent — an install must not be entered twice — but CIU-249 **carve (a)** only declares and exposes it; enforcement is carve (b) ("mode memory"), a separate package. A declaration that nothing enforces would read as a guarantee while providing none, so the stack does not depend on it: `hooks/init_wordpress.sh` probes `wp core is-installed` and exits 0 without touching the database when the site exists. The wrapper additionally deletes the previous receipt before every mode run, because a stale receipt would otherwise stand in for a new one.
