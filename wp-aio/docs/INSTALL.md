# Installing and operating wp-aio

wp-aio is a generic WordPress stack — WordPress and MariaDB — packaged as a self-contained CIU
**root**. `get.py` downloads one release bundle, verifies it, and builds a private venv from the
**bundled** `ciu` and its dependency wheels. Nothing is fetched from PyPI or GitHub after the
download, and the stack runs from one path (`stack/`) that never changes between updates.

**This release contains no site content.** No database, no export, no `.wpress` archive, no
uploads, no theme or plugin payload and no credential is part of the bundle: the bundle is the
stack and its machinery. The operator supplies their own export at `bootstrap.sh init --export`
(WXR, content only) or `init --restore` (an All-in-One WP Migration `.wpress`, a whole site).

All examples use `example.test`, a reserved placeholder; use your own domain.

## 1. What you get

```text
/srv/wp-aio-instance/              instance root (system scope)
  bin/ciu                          -> ../current/venv/bin/ciu (the bundled ciu)
  bin/wp-aio                       instance launcher: runs the stack's bootstrap.sh
  bin/wp-aio-installer             copy of get.py for update / status / rollback
  current                          -> releases/<tag>-<sha12>-<variant>   (atomic switch)
  releases/                        previous releases kept for rollback
  stack/                           THE CIU ROOT: always run the stack from here
    ciu                            stub: execs the ciu pinned by `current` (this is `stack/ciu`)
    bootstrap.sh, bootstrap.env    the stack's one wrapper and its committed config
    hooks/                         the one-shot jobs and the host-side URL/drop-in logic
    ciu*.j2                        CIU templates (the root's render inputs)
    imports/                       the operator's slot for an export or archive (ignored)
    .git, .gitignore               a one-commit repository so ciu can run (see 6)
    .ciu/                          ciu state: secrets, receipts, the applied domain set
```

Container names derive from `wp-aio-<INSTANCE_ID>`; `<INSTANCE_ID>` is derived from the physical
path `/srv/wp-aio-instance/stack`, which is why that path is stable. The stack publishes **no
host port**: the host-side edge owns 80/443 and routes the configured domain set to the
`wp-aio-web` router over the internal network.

## 2. Requirements

- Linux x86_64 with Docker (the daemon socket must be usable by root), `git`, `bash` and
  `python3` 3.13 or 3.14.
- `git` is not for the repository: a standalone CIU root that is **not** a git repository
  cannot run `ciu env generate` or `ciu up` (CIU-163). The installer creates an empty identity
  in `stack/` so an instance never needs a vbpub checkout.
- The bundle is per interpreter: `--variant py313` for Python 3.13, `--variant py314` for
  Python 3.14 (`python3 --version` tells you which). A mismatch fails closed at install — the
  platform wheels do not match the interpreter.
- DNS for the name(s) you configure, pointing at this host, and a firewall (host and provider)
  that admits the edge's 80/443.
- A released `ciu` at or above **7.31.1**. Four separate requirements landed in four releases.
  `ciu up --mode` arrived in `7.29.0` (CIU-249 carve (a)); a VENDORED ciu resolving its OWN project
  root arrived in `7.30.0` (CIU-254), and before it the documented `bin/wp-aio init` run from the
  instance root refused `[no-ciu-root]`, because root resolution only looked at `--root-folder` or
  above the caller's directory while this bundle's CIU root sits below it; `7.31.0` fixes CIU-256,
  which made **every** `--mode` run unusable (on `7.30.0` the mode-transition residue sweep removed
  every container it had just started, so the install job died before writing its receipt and
  `init` waited out its timeout with the stack gone); and `7.31.1` fixes CIU-257, which matters
  specifically for a NATIVE install like this one. On `7.31.0` a stack at a path the host mount
  table does not know could adopt **another project's** `PHYSICAL_REPO_ROOT` and `INSTANCE_ID` from
  a `devcontainer.local_folder` label, so it came up under a borrowed identity and network. On
  `7.31.1` that label only answers for a root it actually contains. A bundle built on an older
  released ciu installs and then cannot complete `init`, or completes it under a borrowed
  identity; see 7.

## 3. Install

```bash
install -d -m 0755 /srv/wp-aio-instance
# Fetch get.py from the RELEASE TAG, not the moving `main` branch (it runs as root).
TAG='wp-aio-vX.Y.Z' # replace with the release tag
curl -fsSLO "https://raw.githubusercontent.com/volkb79-2/vbpub/${TAG}/wp-aio/get.py"
sudo python3 get.py install --version "$TAG" --variant py313
cd /srv/wp-aio-instance/stack
# If Docker has no group entry, use: sudo env DOCKER_GID=<gid> ./ciu env generate
sudo ./ciu env generate
sudo env PUBLIC_FQDN=example.test ./ciu check
```

`ciu env generate` writes this root's own CIU identity. `ciu check` renders the templates offline
and starts nothing: it validates the root, its Compose render and the `pre_compose` host rule.
`PUBLIC_FQDN` is the host's DNS suffix; the stack's default hostname is `wp-aio.<suffix>`, and
the same `pre_compose` hook refuses a scheme, port or path in any configured host on **every**
`ciu up`, not only in `ciu check`.

For a `--scope user` install the root is `${XDG_DATA_HOME:-~/.local/share}/wp-aio-instance`;
run every stack command as that user and export `CGROUP_PARENT_DEV_INTERACTIVE` first, naming a
**loaded** slice (`systemctl list-units --type=slice` lists the candidates), because ciu >= 7.28.0
refuses `ciu up` without it.

## 4. Install WordPress, then publish

Every stack command is the launcher, which runs `stack/bootstrap.sh` with the bundled ciu first on
`PATH`. From anywhere:

```bash
sudo /srv/wp-aio-instance/bin/wp-aio init                              # empty site, published NOWHERE
sudo /srv/wp-aio-instance/bin/wp-aio init --export   /srv/wp-aio-instance/stack/imports/site.xml
sudo /srv/wp-aio-instance/bin/wp-aio init --restore  /srv/wp-aio-instance/stack/imports/site.wpress
sudo /srv/wp-aio-instance/bin/wp-aio configure --domain example.test
sudo /srv/wp-aio-instance/bin/wp-aio status
sudo /srv/wp-aio-instance/bin/wp-aio up
```

`init` renders `ciu up --mode init`: the stack is published **nowhere** while the installer runs.
The admin password is CIU-generated and reported as a **path**, `<root>/stack/.ciu/secrets/wp_aio/admin_password`
(mode 0600) — never printed. A full-site restore reports the archive's own administrators instead
(`ADMIN=archive`), because the generated password was never applied to that site.

### The optional restore, step by step

`init` has exactly one optional input, and there are two kinds. Doing nothing gives you an empty
site you configure by hand; the WXR route adds content; the `.wpress` route replaces the whole
site. Both files must sit under `stack/imports/` (ignored, and never part of any release).

```bash
# -- file layout -------------------------------------------------------------
sudo install -d -m 0755 /srv/wp-aio-instance/stack/imports
sudo cp /path/to/site.xml     /srv/wp-aio-instance/stack/imports/
sudo cp /path/to/site.wpress  /srv/wp-aio-instance/stack/imports/
sudo chmod 0644 /srv/wp-aio-instance/stack/imports/site.*

# -- (i) official WordPress WXR: content only, site is installed first --------
sudo /srv/wp-aio-instance/bin/wp-aio init \
     --export /srv/wp-aio-instance/stack/imports/site.xml

# -- (ii) All-in-One WP Migration .wpress: the whole site ---------------------
sudo /srv/wp-aio-instance/bin/wp-aio init \
     --restore /srv/wp-aio-instance/stack/imports/site.wpress
#     add --theme-from-package if the archive's own template/stylesheet options
#     are empty but package.json names the theme (see below)
```

What each route actually does, because they are not interchangeable:

| | `--export` (WXR) | `--restore` (`.wpress`) |
|---|---|---|
| installs WordPress first | **yes** (`wp core install`) | **no** — the dumped database *is* the site |
| carries | posts, pages, terms | database, theme PHP, plugins, uploads |
| administrator | the CIU-generated account | the archive's own users (`ADMIN=archive`) |
| receipt | `INSTALLED=yes`, `IMPORTED=yes` | `RESTORED=yes`, `RESTORE_TYPE=wpress`, `THEME`, `THEME_SOURCE`, `PLUGINS`, `TABLES` |
| re-run on an installed site | refuses (`STATUS=failed`) | refuses (`STEP=probe-installed`) |

**Both are refused together** — one input, one contract. The kind is detected by **content, not
extension**: a `.wpress` begins with its `package.json` record at offset 0 and a WXR begins with
XML, so renaming a file cannot send it down the wrong route (a `.wpress`-named XML is refused,
naming what was found and telling you to use `--export`). `--restore` also refuses an archive
that would not fit the volume with the configured headroom (`WP_AIO_RESTORE_SPACE_MARGIN`, a
percentage of the archive's size) rather than half-writing a site.

**The theme flag.** A measured archive contradicts itself: it ships the theme's PHP files while
its own `template`/`stylesheet` options are empty. The default keeps the dump's values and says
so (`THEME_SOURCE=repair`, with `THEME` empty rather than quietly repaired);
`--theme-from-package` applies the `Template`/`Stylesheet` named in `package.json` instead and
reports `THEME_SOURCE=archive`. Neither path is silent, and neither is a guess.

A restore rewrites two things **before** the import: the archive's stored origin (read from its
own `siteurl`) and its table prefix, so the imported tables agree with this site's
`wp-config.php`. `wp core is-installed` is the postcondition that proves it.

If a restore fails halfway, it does not silently succeed on a retry: a second import on an
installed site would not be performed, so reviving a failed import needs a **fresh volume** (or
a manual `wp db import`). Plan the restore on a fresh install.

`configure` rewrites stored URLs to the canonical (first) domain, installs the host allowlist
drop-in, and then publishes the whole set with a normal `ciu up` once the job's receipt says `ok`.
The applied set is recorded only after an `ok` receipt; `up` refuses a set whose receipt is not
`ok`. A configured set **replaces** the stack's default host.

## 5. The three supported workflows

### (a) Run it on the host itself, no public DNS

For inspection on the machine the stack runs on, configure a name that resolves to this host and
let the PHP drop-in do the URL work:

```bash
sudo /srv/wp-aio-instance/bin/wp-aio init --restore /srv/wp-aio-instance/stack/imports/site.wpress
sudo /srv/wp-aio-instance/bin/wp-aio configure --domain site.localhost
```

- A bare `localhost` is **one DNS label**, and the stack's shared bare-hostname rule refuses it
  (`configure` echoes the value and writes no domain set). `*.localhost` resolves to the loopback
  in browsers and systemd-resolved (RFC 6761), so `site.localhost` is the local name; a name you
  add to `/etc/hosts` pointing at the host works too.
- The **multi-domain fix in PHP** is the drop-in: `configure` runs `wp search-replace` over the
  stored content and installs an mu-plugin that derives `WP_HOME`/`WP_SITEURL` per request from
  `Host`, for the allowlisted set only. Stored URLs and per-request URLs are therefore rewritten
  server-side, with no public DNS in the loop; a Host outside the allowlist keeps the stored value
  (Host-injection guard).
- Reach it through the host's edge at the name you configured — the stack publishes no host port
  of its own. A name the edge cannot serve a certificate for answers nothing, and the edge's
  certificate is a name it must be able to issue; that is an edge concern, not a stack one.

### (b) Rename it to a new domain

```bash
sudo /srv/wp-aio-instance/bin/wp-aio configure --domain new.example --domain also.example
```

The first `--domain` is canonical: stored content is rewritten to it, and the drop-in derives URLs
for every domain in the set. The stack is then published at exactly that set, so the new name needs
DNS pointing at this host **and** the edge serving it. Keep the name that works today in the set
until the new one resolves, and put the name you want stored URLs rewritten to first. A repeat
`configure` also rewrites content that points at a domain the previous run applied and this one
drops, so a removed domain does not leave pages pointing at a host that no longer routes.

### (c) Restore as-is, keeping the archive's own domain

```bash
sudo /srv/wp-aio-instance/bin/wp-aio init --restore /srv/wp-aio-instance/stack/imports/site.wpress
sudo /srv/wp-aio-instance/bin/wp-aio configure --domain <the archive's own domain>
```

The stored URLs stay the archive's own domain: `configure` names that domain as canonical, so the
rewrite is a no-op and the published set is the archive's host. What the operator must then ensure
is outside the stack: DNS for that name points at this host, and the edge serves that name. Passing
the archive's domain to `configure` is the supported way to say "publish this name"; do not treat
an imported URL as an implicit routing instruction. A restore also rewrites the archive's stored
origin and database table prefix *before* the import, so the receipt's `THEME`, `THEME_SOURCE`,
`PLUGINS`, `TABLES` and `PERMALINKS` describe what actually landed.

## 6. Updating and rolling back

```bash
sudo /srv/wp-aio-instance/bin/wp-aio-installer update --variant py313
sudo /srv/wp-aio-instance/bin/wp-aio status                 # status of the stack, from the stack
sudo /srv/wp-aio-instance/bin/wp-aio-installer status
sudo /srv/wp-aio-instance/bin/wp-aio-installer rollback
```

`update` installs the newest release (or `--version TAG`), keeps the previous one for rollback, and
re-syncs `stack/` to the new release. The sync touches only the files the release ships: `.ciu/`
(secrets, receipts, the applied domain set), `imports/`, rendered TOML and Compose and `vol-*` are
never written or deleted, and a file you edited under `stack/` that the new release would change
makes the sync **refuse** before `current` moves (`--overwrite-local` replaces it, saving the
original under `shared/overwritten/`). `rollback` re-points `current` at the previous release and
re-syncs `stack/` the same way. Neither action rewrites your domain set or your data.

The variant is remembered: a later `update` without `--variant` stays on the interpreter the
instance was installed with.

## 7. Limits

- **No content ships.** The bundle carries the stack, its hooks, templates and docs. An operator
  supplies their own WXR export or `.wpress` archive; `stack/imports/` is the gitignored slot for
  it, because the host Docker daemon resolves a bind source from the host filesystem and refuses a
  path it cannot see.
- **ciu floor.** Releases are built against the latest released `ciu`, and the floor is `7.31.1`.
  `bootstrap.sh init` and `configure` drive `ciu up --mode`, which arrived with CIU-249 carve (a) in
  `ciu 7.29.0`; on a ciu older than that the install succeeds and `init` stops with

  ```text
  wp-aio: rendering CIU mode 'init'
  [ERROR] ciu up: unrecognized arguments: --mode init
  wp-aio: ciu up --mode init failed with exit 2; see <root>/stack/.ciu/wp-aio/run/init.ciu.log
  ```

  Between `7.29.0` and `7.30.0` the failure is quieter and worse: every container the run starts is
  removed again before the install job can write its receipt (CIU-256), so `init` waits out its
  timeout and leaves no stack, and the run still records the mode as completed — a retry then
  refuses against a site that does not exist. `7.31.1` additionally fixes the instance identity a
  NATIVE install resolves (CIU-257): on `7.31.0` a root outside the host mount table could adopt
  another project's `PHYSICAL_REPO_ROOT` and `INSTANCE_ID`. Install a bundle built against `7.31.1`
  or later; nothing else changes.
- **Unsigned releases.** Integrity rests on the SHA-256 sidecar and the in-bundle manifest, served
  from the same origin as the bundle: that detects corruption, not a compromised publisher.
- **The gate lane is the repository's.** `run-gate.toml` is shipped so the root declares its gate
  next to its stack, but the bundle carries no `tests/`: the suite needs the `ciu` source tree and
  runs from the vbpub checkout, not from an installed instance.
- **One instance per root.** The instance root holds one stack; a second site is a second root.

For adoption detail, the mode contract and what each receipt field means, see the
[consumer guide](CONSUMERS.md). The design reasoning is in the
[design guide](DESIGN-GUIDE.md); working on the project itself (the suite, the gate, the
templates, releasing) starts at [DEVELOPING](DEVELOPING.md).

## 8. Where your credentials live

Every credential is generated by CIU on the first `ciu up` — during `install`, before any prompt —
random per instance, and never committed, rendered into a tracked file or printed by the wrapper:

```text
<root>/stack/.ciu/secrets/wp_aio/admin_password      mode 0600, one line: the WordPress admin
<root>/stack/.ciu/secrets/wp_aio/db_password         the WordPress database user
<root>/stack/.ciu/secrets/wp_aio/db_root_password    MariaDB root
```

`bootstrap.sh init` and `status` print the admin password's **PATH**, never its value; the value
goes into the install container's environment (CIU's `expose_env` contract) and is unset
immediately after `wp core install`, its only consumer. Read it deliberately:

```bash
sudo cat /srv/wp-aio-instance/stack/.ciu/secrets/wp_aio/admin_password
```

The account name is `WP_AIO_ADMIN_USER` (`siteowner` by default); it is configuration, not a
secret. A **full-site restore** is the exception: the archive's own users are the administrators
(`ADMIN=archive`) and the generated installer password was never applied to that site.

`.ciu/` is the only copy of these secrets. Back it up beside your site data, and keep it out of
any backup you hand to someone else.
