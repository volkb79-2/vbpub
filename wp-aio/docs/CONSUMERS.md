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

## Supported content paths

The stack is intentionally indifferent to how WordPress content is created. An operator can configure an empty site, import an official WXR (`init --export`), restore a full-site `.wpress` archive (`init --restore`), or import output produced by `wordpress-salvage` through the same `--export` route (its output is a WXR). The two `init` inputs do not merge: a WXR is content only, while a `.wpress` carries the database, theme, plugins and uploads. Both are detected by content, and a restore rewrites the archive's stored origin to the canonical host with the same cutover the WXR import uses.

The edge contract publishes exactly the applied domain set (the default host alone when no set is configured) and no application-published HTTP ports. A site that needs its original domain later requires an explicit DNS and edge-routing plan; do not treat an imported URL as an implicit routing instruction. The reasons for this separation are in the [design guide](DESIGN-GUIDE.md#why-content-and-site-identity-remain-separate).
