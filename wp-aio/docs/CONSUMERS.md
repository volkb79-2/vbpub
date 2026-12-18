# Consumer guide

`wp-aio` is the generic WordPress runtime described in the [README](../README.md#what-this-project-is-for). It ships both halves: `ciu check` validates the stack offline, and `bootstrap.sh` installs WordPress (`init`), imports WXR content (`--export`) or a full-site archive (`--restore`), rewrites the stored URLs and publishes the stack (`configure` / `up`).

## Validate the stack offline

From the `wp-aio/` directory, provide the host's public DNS suffix through `PUBLIC_FQDN`. On a fresh root, generate its local CIU identity before checking it:

```bash
python3 -m ciu env generate
python3 -m ciu check
```

The root has one registered stack, so `ciu check` includes its Compose-template render and validates it without Docker or container startup. The same `pre_compose` hook runs on every `ciu up`, so CIU refuses an empty suffix or a `wp_aio.public_host` value containing a URL scheme, port, or path before Compose rendering -- not only in `ciu check`. The default hostname is derived from `PUBLIC_FQDN`; tracked site overrides belong in `ciu.toml.j2`, not the generated `ciu.toml`.

## Install, then publish a domain set

From `wp-aio/`, with a CIU identity already generated (see above):

```bash
bash bootstrap.sh init --export imports/site.xml     # private install + import
bash bootstrap.sh configure --domain a.example --domain b.example
bash bootstrap.sh status
```

To bring an instance up **like the original site**, restore a full-site All-in-One
WP Migration archive instead of a WXR (a WXR is content only). Place the archive under
`imports/` (gitignored placeholder) and run it on a **fresh volume**:

```bash
bash bootstrap.sh init --restore imports/site.wpress                    # keep the dump's theme
bash bootstrap.sh init --restore imports/site.wpress --theme-from-package   # take it from package.json
bash bootstrap.sh configure --domain a.example
```

The imported database is the site, so no `wp core install` runs: the archive's own users are the
administrators, and `ADMIN=archive` says so (the generated installer password is not reported for
that site). The receipt also reports `THEME`, `THEME_SOURCE` (`repair` = the dump's own value stood,
`archive` = `package.json` supplied it), `PLUGINS`, `TABLES` and the imported `PERMALINKS`.
A restored site is not published either: publish it with `configure` as above.

`init` renders `ciu up --mode init`: the stack is published **nowhere** while the installer runs, and the admin password is reported as a PATH (`.ciu/secrets/wp_aio/admin_password`, 0600) — never printed. Re-running it on an installed site exits 0 without reinstalling; WITH `--export` it refuses instead (`STATUS=failed`), because a second import is not performed — reviving a failed import needs a fresh volume or a manual `wp import`.

`configure` runs CIU mode `configure` — still private, exactly like `init` — which rewrites stored URLs to the canonical (first) domain and installs the allowlist drop-in; the wrapper then publishes with the normal `ciu up` once that job's receipt says `ok`, at every supplied domain. It refuses to run at all unless the last `init` receipt is `STATUS=ok`. The applied set is recorded only after the configure receipt says `ok`; a failed cutover records nothing, and `up` refuses to publish a set whose receipt is not `ok`. Both are repeatable except for the install, which is idempotent by its own probe. The published set is exactly the `--domain` set, so the default host stops routing until a set names it again.

What the wrapper refuses, loudly and before anything starts:

| input | refusal |
|---|---|
| `--export` pointing at a missing file | the path is echoed; nothing is rendered |
| `--export` outside this CIU root | copy it to `imports/` (gitignored placeholder) — the host Docker daemon cannot bind a path it cannot see |
| `--export` **and** `--restore` together | one input, one contract: the two are refused together |
| `--theme-from-package` without `--restore` | a WXR carries no theme, so the flag would mean nothing |
| `--restore` on a file that does not begin with `package.json` | the detected kind is named; a WXR is told to use `--export` |
| `--restore` on an installed site | `STEP=probe-installed`, `RESTORED=no`: a second import needs a fresh volume (or a manual `wp db import`) |
| `--restore` whose archive does not fit the volume | refused below `WP_AIO_RESTORE_SPACE_MARGIN` (a percentage of the archive size) instead of half-writing |
| `--domain` that is not a bare hostname | the offending value is echoed; no domain set is written |
| a mode whose one-shot wrote no receipt | the job log tail is shown and the command fails |

To validate the mode declarations without Docker, from `wp-aio/`:

```bash
python3 -m ciu up --mode init --dry-run
python3 -m ciu up --mode configure --dry-run
python3 -m ciu check
```

## The object model: one CIU root, three CIU modes

`wp-aio` ships a CIU **root**, not a Python package: `ciu.toml.j2` (the sparse site-override
point), `ciu.global.defaults.toml.j2` (what makes this tree its own root), `ciu.defaults.toml.j2`
(the stack defaults and image pins) and the three Compose templates, one per mode. Two front ends
drive it:

- `bootstrap.sh` (or the installed `wp-aio` launcher) is the operator's one wrapper. It validates
  arguments and files, starts a mode, waits for that mode's one-shot **receipt** and prints what
  the run did. It adds what CIU does not: CIU-249 carve (a) renders and runs a mode but verifies
  nothing about the install, and the declared `repeat` is not enforced.
- `ciu` is the engine. `ciu up --mode init|configure|normal` selects WHICH TEMPLATE SET a stack
  renders: `init` and `configure` merge an overlay that carries a one-shot job and publishes
  **nothing** (no edge label, no ingress network), and `normal` is the steady state that publishes
the configured domain set.

| mode | rendered by | publishes? | one-shot job | receipt |
|---|---|---|---|---|
| `init` | `bootstrap.sh init` | no | `hooks/init_wordpress.sh`, or `hooks/restore_wordpress.sh` for `--restore` | `stack/.ciu/wp-aio/run/init.receipt` |
| `configure` | `bootstrap.sh configure` | no (the wrapper runs a normal `ciu up` after an ok receipt) | `hooks/configure_wordpress.sh` | `stack/.ciu/wp-aio/run/configure.receipt` |
| `normal` | `bootstrap.sh up` | yes | none | — |

**A plain `ciu up` is NOT equivalent to `bootstrap.sh up` once a domain set is configured**, and
the mode table above said it was. `bootstrap.sh up` reads the applied set from
`stack/.ciu/wp-aio/run/domains.env`, exports it as `wp_aio.public_hosts`, and refuses to publish
when the `configure` receipt behind that record is not `ok`. A bare `ciu up` supplies neither, so
the template falls back to the single default host (`wp-aio.<PUBLIC_FQDN>`) and the configured set
stops being published — measured on a live instance, where a bare `ciu up --deploy` silently
reverted a site from its two configured domains to the default host. Reach the steady state through
`bootstrap.sh up`; use a bare `ciu up` only while no set is configured.

## How the hooks interact

- `hooks/validate_public_host.py` is CIU's `pre_compose` hook and runs on **every** `ciu up`
  (and in `ciu check`), before Compose rendering. It refuses a `wp_aio.public_host` or a
  `wp_aio.public_hosts` entry that is not a bare DNS hostname: a value carrying a scheme, port or
  path renders a router rule traefik cannot parse, and an unparseable rule discards the WHOLE
  router — every domain 404s. The set it validates is the set `bootstrap.sh` exported, so the
  validated rule and the runtime allowlist are one fact.
- The one-shot jobs run as UID 33:33 (the cli image is Alpine UID 82, the WordPress volume is
  Debian UID 33) and write their receipt into the sticky drop box `stack/.ciu/wp-aio/run/`. A
  receipt is how a job proves itself; `bootstrap.sh` reads it and refuses to claim success for a
  job that did not finish. Fields:

  | receipt | field | meaning |
  |---|---|---|
  | both | `MODE`, `STATUS`, `STEP` | the mode that ran, `ok`/`failed`, and the step reached |
  | `init.receipt` | `INSTALLED`, `IMPORTED` | whether `wp core install` ran and whether a WXR import ran |
  | `init.receipt` (restore) | `RESTORED`, `RESTORE_TYPE`, `THEME`, `THEME_SOURCE`, `PLUGINS`, `TABLES`, `ADMIN`, `PERMALINKS` | a whole-site restore: its archive type, the theme and WHICH source decided it (`repair` = the dump's own value stood, `archive` = `package.json` supplied it), counts, whose administrators the site has, and the imported permalink structure |
  | `configure.receipt` | `REWRITE_TARGETS`, `DOMAINS`, `CANONICAL` | how many origins the search-replace TARGETED, the set written to the drop-in allowlist, and the canonical domain |
  | both | `CANONICAL`, `FINISHED_AT` | the host stored URLs were written to, and when the job ended |

  `bootstrap.sh configure` records the applied set in `stack/.ciu/wp-aio/run/domains.env`
  (`CANONICAL`, `HOSTS`, `APPLIED_AT`) only **after** the receipt says `ok`; `up` refuses to
  publish a recorded set whose last configure receipt is not `ok`.

## What `bootstrap.sh` read and what CIU owns

- `bootstrap.env` (committed, beside `bootstrap.sh`) plus the ignored `bootstrap.env.local`
  beside it are the stack's configuration: the ciu executable, the host interpreter, timeouts,
  poll cadence, the restore space margin and the run directory. A value the caller already
  exported wins over both, so `KEY= cmd` means "use the configured value" and `KEY=x cmd` means
  `x`. The wrapper refuses to run when a key is still unset: it never invents one inline.
- CIU owns everything under `stack/.ciu/`: the generated secrets (`GEN_LOCAL` directives, mode
  0600) and the identity. `bootstrap.sh` prints the **path** of the admin credential and never
  its value; a container that a mode starts sees `expose_env` values in its environment (that is
  CIU's contract, not this stack's), which is why `init` unsets the admin password immediately
after `wp core install`, its only consumer.
- Nothing site-specific is committed: the domain set, receipts and logs live under `.ciu/`, and
  the render is `ciu`'s.

## The domain-set contract

A configured set **replaces** the stack's default host (that changed in fix4). With no set, the
edge rule is the default host `wp-aio.<PUBLIC_FQDN>` alone. With a set, the edge rule and the
runtime Host allowlist are exactly that set, so a host the router publishes is a host the drop-in
derives URLs for — and a host that still resolves is never redirected to a new name whose DNS may
not exist yet. Keep the host that works today in `--domain` until the new one resolves.

## The three supported workflows

**(a) run it on the host itself.** Configure a name that resolves to this machine and let the PHP
drop-in do the URL work: `bootstrap.sh configure --domain site.localhost` (a bare `localhost` is
ONE DNS label and the shared bare-hostname rule refuses it; `*.localhost` is loopback by RFC 6761,
and a name in `/etc/hosts` works too). `configure` runs `wp search-replace` over stored content and
installs the mu-plugin that derives `WP_HOME`/`WP_SITEURL` per request for the allowlisted hosts
only — the multi-domain fix in PHP — so the site answers correctly with no public DNS. Reach it
through the host's edge at that name; the stack publishes no host port.

**(b) rename it to a new domain.** `bootstrap.sh configure --domain new.example [--domain
other.example]`: the FIRST entry is canonical and stored content is rewritten to it, the whole set
is published, and a repeat run also rewrites content pointing at a domain the previous run applied
and this one drops. What you must then ensure: DNS for the name points at this host, and the edge
serves it.

**(c) restore as-is, keeping the archive's own domain.** `bootstrap.sh init --restore
imports/site.wpress`, then `configure --domain <the archive's own domain>`. The stored URLs stay
the archive's own domain, so the rewrite is a no-op and the published set is that host; DNS for it
must point at this host and the edge must serve it. Passing the archive's domain to `configure` is
the supported way to say "publish this name" — an imported URL is never an implicit routing
instruction.

## Where the input file must live

Under `stack/imports/` — in the development checkout, `wp-aio/imports/` — because the host Docker
daemon resolves a bind-mount source from the HOST filesystem, and `bootstrap.sh` refuses a path
outside this CIU root. The directory is a gitignored placeholder (only its `README.md` and
`.gitignore` are tracked) and it is **not** part of any release bundle: a release ships the slot,
never the operator's data. `init --export` takes an official WXR export, `init --restore` an
All-in-One WP Migration `.wpress`, and both are detected by content rather than by extension.

## Supported content paths

The stack is intentionally indifferent to how WordPress content is created. An operator can configure an empty site, import an official WXR (`init --export`), restore a full-site `.wpress` archive (`init --restore`), or import output produced by `wordpress-salvage` through the same `--export` route (its output is a WXR). The two `init` inputs do not merge: a WXR is content only, while a `.wpress` carries the database, theme, plugins and uploads. Both are detected by content, and a restore rewrites the archive's stored origin to the canonical host with the same cutover the WXR import uses.

The edge contract publishes exactly the applied domain set (the default host alone when no set is configured) and no application-published HTTP ports. A site that needs its original domain later requires an explicit DNS and edge-routing plan; do not treat an imported URL as an implicit routing instruction. The reasons for this separation are in the [design guide](DESIGN-GUIDE.md#why-content-and-site-identity-remain-separate).
