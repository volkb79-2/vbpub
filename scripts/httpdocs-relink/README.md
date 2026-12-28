# httpdocs-relink

`httpdocs-relink` is a generic, stdlib-only Python 3.11+ scanner/converter for a
webroot (`httpdocs` / `public_html`) that carries absolute links to the site's
own host. It rewrites ordinary content references to **root-relative** paths so
the same tree works under an arbitrary domain, while leaving server
configuration untouched and reporting every item that needs a human decision.

It is not WordPress-aware. WordPress stores much of its content in the
database, which a file scan cannot see: use `wp search-replace` for that (in
this repository `wp-aio/hooks/wp_aio_common.sh` `rewrite_origin` does the
database-side rewrite). `httpdocs-relink` is the file-system-side complement
for static or non-WordPress trees; for a mixed site, run both as appropriate.

## Usage

```bash
# read-only scan (default)
python3 scripts/httpdocs-relink/httpdocs_relink.py \
  --root /path/to/httpdocs \
  --old-host old.example --old-host www.old.example \
  --report-dir /tmp/relink-report

# perform the rewrites (same report dir, originals copied to backup/)
python3 scripts/httpdocs-relink/httpdocs_relink.py \
  --root /path/to/httpdocs \
  --old-host old.example --old-host www.old.example \
  --apply --report-dir /tmp/relink-report

# domain-bound references (canonical/og:url/JSON-LD/sitemap/robots) go to the
# new canonical host instead of becoming root-relative
python3 scripts/httpdocs-relink/httpdocs_relink.py \
  --root /path/to/httpdocs \
  --old-host old.example --new-domain new.example \
  --apply --report-dir /tmp/relink-report
```

`convert` is an alias subcommand for `--apply`. `--dry-run` is always safe and
never writes content files (it overrides `--apply`/`convert`).

When `--old-host` is omitted, **scan mode** only detects and suggests site
hosts: it counts absolute URLs that also appear in `.htaccess`
`RewriteCond %{HTTP_HOST}`, `<link rel="canonical">`, `og:url` or a sitemap
`<loc>`/`<xhtml:link>`, then prints:

```text
detected site hosts: old.example, www.old.example (re-run with --old-host old.example --old-host www.old.example)
```

`--apply` refuses to run without an explicit `--old-host` (fail closed).

### Options

| Option | Meaning |
|---|---|
| `--root DIR` | content directory (required; must exist, be a directory, and not be a symlink) |
| `--old-host HOST` | site host currently used in content; repeatable. Exact host match, case-insensitive. `www.` is matched only when listed as its own `--old-host`. |
| `--new-domain HOST` | bare canonical new host used **only** for domain-bound references; without it those stay untouched and are listed as manual checks |
| `--report-dir DIR` | output directory (default `<cwd>/relink-report`); refused if inside `--root` unless `--allow-report-inside` |
| `--backup-dir DIR` | originals before rewrite, preserved relative paths (default `<report-dir>/backup`); refused if inside `--root` unless allowed |
| `--ext EXT` / `--exclude-ext EXT` | override/remove scanned extensions (comma-separated or repeatable) |
| `--include-php` / `--no-php` | rewrite PHP/PHTML/INC files (flagged `review`) or only report them (default: report only) |
| `--max-file-bytes N` | skip larger files and report them as manual checks (default 5 MiB) |
| `--quiet` | suppress console summary (errors still go to stderr) |
| `--version` | print version |

Exit codes (also in `--help`): `0` scan/apply success; `1` refused or I/O
error; `2` usage error (unknown flag, missing required argument, bad typo).

## What is scanned and rewritten

Text extensions scanned by default: `.html .htm .css .js .mjs .cjs .json .xml
.svg .txt .md .webmanifest` plus PHP (`--include-php` controls rewriting only;
PHP is scanned and reported either way) and server config (`.htaccess`, `.conf`,
never rewritten). Everything else (binaries, images, fonts, archives, PDF) is
skipped and counted by extension. Files larger than `--max-file-bytes`, invalid
UTF-8 files and symlinks are never touched.

Matching is exact on the listed `--old-host` values and covers `http://`,
`https://` and protocol-relative `//host`. A matched URL may include a path,
query and fragment; a bare host becomes `/`, and a duplicated leading slash in
the path is collapsed to one (`https://old.example//x` -> `/x`).

Context detection is cross-line: tags split over several lines, JSON keys whose
value is on a following line, and backtick template literals / `fetch()` calls
spanning lines are read as a whole file. Tag scanning is quote-aware, so a `>`
inside a quoted attribute value (`data-note="a > b"`) does not end the tag and a
`<` inside a quoted value never starts a tag. Markup states are explicit: the
`<!--` and `<![CDATA[` openers are consumed without entering attribute-quote
state and without suppressing real tags (their interiors scan as text), other
`<!...>`/`<?...>` declarations are skipped through `>`, and a closed `<script>`
or `<style>` start tag treats its body as raw text until the matching closing
tag (`</script/>` and `</style/>` also close raw-text blocks; inline
`<script type="application/ld+json">` spans end at the same `</script` forms,
including `</script/>`). Nothing inside a `<script>`/`<style>` raw-text body is
a markup tag; a markup-shaped domain-bound reference in that body (for example
a canonical link or `og:url` meta emitted from a script) is reported as manual
`domain-bound` and left untouched in both modes rather than root-relativised,
including when its attribute quotes are written with one level of backslash
escaping (`\"`/`\'` inside a JS/CSS string), while plain URLs there remain
ordinary content rewrites. `axios.<method>(...)` calls and nested template literals are treated like
their plain forms, and a `+` inside a quoted fetch/axios argument is not
mistaken for concatenation. When the context cannot be proven (for example an
unclosed tag or an ambiguous unquoted `<`), the URL is reported as a manual
check and left untouched rather than root-relativised.

### Rule 1 — ordinary content references → root-relative

In HTML attributes (`href`, `src`, `srcset`, `poster`, `action`, `data-*`, icons),
CSS `url(...)`/`@import`, JS/JSON/XML/text, a reference to an old host is
rewritten to a leading-`/` root-relative path, preserving query and fragment:

```text
https://old.example/path?q=1#frag  ->  /path?q=1#frag
//old.example/x                    ->  /x
http://old.example                 ->  /
```

Root-relative is used rather than page-relative because a page-relative link on
a nested SPA route resolves against the wrong directory; a leading `/` is
correct under any domain and any route depth.

### Rule 2 — domain-bound references → new canonical absolute URL

These must remain absolute and name the new host:

- `<link rel="canonical" href="...">`
- `<link rel="alternate" hreflang="..." href="...">`
- `<meta property="og:url" content="...">`
- JSON-LD `"url"` and `"@id"` values (inline
  `<script type="application/ld+json">` or `.json`)
- `sitemap.xml` `<loc>` and `<xhtml:link href>`
- `robots.txt` `Sitemap:` lines

With `--new-domain new.example` a matched reference becomes
`https://new.example/<path>` (query/fragment preserved; a duplicated leading
slash is collapsed as in Rule 1). Without `--new-domain` it is left untouched
and listed under **needs manual check: domain-bound reference (pass
--new-domain)**.

Broad JSON scope: for `.json` files the `"url"`/`"@id"` rule applies to every
`.json` file, not only JSON-LD. Markup/JSON context is recognised across lines;
for a non-JSON-LD app config whose `url` values must stay as they are, exclude
that file's extension or keep it outside the scanned tree.

`<meta property="og:image">` and `twitter:image` are reported as manual checks
when they point at the old host (social crawlers expect absolute URLs);
`<link rel="icon">` is treated as an ordinary content reference. `<base href>`
is always reported and never rewritten.

### Rule 3 — third-party origins are never changed

In content files, any `http(s)://` or `//` URL whose host is neither an explicit
`--old-host` nor the `--new-domain` host is untouched and listed under
**"Third-party origins left untouched (verify they are still reachable and
correct)"**. A plain `http://` third-party URL is also reported as mixed-content
under HTTPS. The `--new-domain` host is treated as an own canonical host and is
not listed as third-party or mixed-content (so a re-scan after `--apply
--new-domain` is clean).

`_scan_config` handles `.htaccess`/`*.conf` only: it reports host/CSP config
lines as manual checks and never records third-party origins or mixed-content
for URLs in server config.

### Rule 4 — server config is never auto-rewritten

`.htaccess` and `*.conf` are scanned but never rewritten, in v1. Reported under
**"needs manual check: server config hard-codes the old host"** with line
numbers and the line text:

- `RewriteCond %{HTTP_HOST} ...` and `RewriteRule ...` host rules involving an
  old host,
- `Header set Content-Security-Policy` origins,
- `Redirect` / `RedirectMatch` pointing at a host.

Server-config files are scanned only for those manual checks (`_scan_config`);
their URLs are not counted as third-party origins and `http://` config URLs are
not reported as mixed-content. The stack's domain set is operator data;
regenerate/replace the canonicalization rule and CSP origins for the new domain
yourself.

### Rule 5 — always reported as manual checks (never altered)

- PHP files containing own-host URLs when `--no-php`/default (pass
  `--include-php` to rewrite them as `review`);
- own-host URLs in PHP files on lines containing `mail(`, `header(`, `curl_*`,
  `json_encode`, or SQL strings — hint: may be an email/API payload where a
  root-relative URL would be wrong. The `php-payload` rule applies only to PHP
  files (`is_php`), not to JS, HTML or Markdown lines;
- runtime-built JS URLs: `location.host`, `location.origin`,
  `window.location`, (nested) template literals with `${...}`,
  `fetch(`/`axios` (including `axios.get(`/`axios.post(`) with string
  concatenation (detected across lines);
- URLs whose markup/tag context is unclosed or cannot be proven (reported as
  `manual-context` or `domain-bound` and never rewritten);
- markup-shaped domain-bound references inside a `<script>`/`<style>` raw-text
  body (runtime-emitted markup): reported as manual `domain-bound` and left
  untouched in both modes, deliberately more conservative than rewriting them
  with `--new-domain`; escaped-quote spellings (`\"`/`\'`, one JS/PHP escape
  level) are decoded for classification and treated the same way;
- tag-shaped domain-bound references in `.js`/`.mjs`/`.cjs` string literals
  (escaped or unescaped attribute quotes): reported as manual `domain-bound`
  with the JS-string hint and left untouched in both modes; plain JS URL
  literals and URLs in comments or plain code remain ordinary content rewrites;
- a database reminder on every run: a file scan cannot see rows in MySQL /
  MariaDB / Supabase / WordPress; use `wp search-replace` for WordPress and
  app-specific SQL for other databases;
- mixed-content `http://` third-party links;
- `<base href>` tags and OG/Twitter image URLs on the old host;
- files skipped for size, encoding, symlink or non-text extension.

### Rule 6 — idempotence

A second run on converted content finds zero own-host references and reports
zero changes; with `--new-domain` it also reports zero third-party origins and
zero mixed-content entries for the new canonical host. Rewriting is
line-preserving (line numbers stay stable).

## Change log and JSON report

Both files are written into `--report-dir`:

- **`relink-changes.md`** — human-readable log. Header (command, root, old
  hosts, new domain, timestamp, mode), summary table (files scanned/changed,
  total replacements, per-rule counts, per-old-host counts, third-party origin
  count, manual-check count, skipped count), then one section per changed file
  with `L<n>: <category> — <old> → <new>` lines (consecutive identical
  replacements are grouped; long strings truncated with `…`), then per-file
  "Needs manual check" sections and global reminders, third-party origins,
  skipped files, and a `Files with no changes: N` count.
- **`relink-report.json`** — deterministic key order (`tool`, `root`,
  `old_hosts`, `new_domain`, `mode`, `findings`, `manual`, `third_party`,
  `skipped`, `summary`) for tests and diffs between two runs.

In `--apply` mode `relink-changes.plan.md` is written **before** any content is
rewritten; the final `relink-changes.md` records what was written (`applied`).
Re-running overwrites the same filenames — keep the apply report/backup if you
need to verify the work later. A scan after apply writes a new zero-change
report.

### Worked example (`example.test` fixture hosts)

Content before:

```html
<link rel="canonical" href="https://old.example/">
<a href="https://old.example/path?q=1#frag">Docs</a>
<img src="https://old.example/a.png" srcset="https://old.example/a.png 1x, https://old.example/a2.png 2x">
<script src="//old.example/app.js"></script>
<link rel="stylesheet" href="https://cdn.other.test/x.css">
```

Run with `--old-host old.example --new-domain new.example --apply`. Content
after:

```html
<link rel="canonical" href="https://new.example/">
<a href="/path?q=1#frag">Docs</a>
<img src="/a.png" srcset="/a.png 1x, /a2.png 2x">
<script src="/app.js"></script>
<link rel="stylesheet" href="https://cdn.other.test/x.css">
```

Change log excerpt:

```text
### `index.html`

Rule counts: content=4, domain-bound=1

- L1: domain-bound — https://old.example/ → https://new.example/
- L2: content — https://old.example/path?q=1#frag → /path?q=1#frag
- L3: content — https://old.example/a.png → /a.png
- L3: content — https://old.example/a2.png → /a2.png
- L4: content — //old.example/app.js → /app.js
```

The `https://cdn.other.test` stylesheet is untouched and listed under third-party
origins. A `.htaccess` containing `RewriteCond %{HTTP_HOST} ^old\.example$`
stays byte-identical and is listed under manual checks.

## Safety rules

- Never follows symlinks inside the tree; symlinks are skipped and reported.
  Refuses a `--root` that is itself a symlink.
- `--apply` writes atomically (temp file in the same directory + rename),
  preserving the file mode, and only rewrites files that actually changed.
- The original is copied to `--backup-dir` with the same relative path before
  the first rewrite; a second apply does not overwrite an existing backup.
- The report directory (and backup directory) must not be inside `--root`
  unless `--allow-report-inside`; reports have no business being served.
- Refuses `--apply` without an explicit `--old-host`; refuses hosts carrying a
  scheme, port, path, space or comma; refuses an unreadable/badly encoded file
  by skipping it (never `chmod`s it) and reporting it.
- Never writes outside `--root`; deterministic sorted output ordering.

## Tests and gate

`tests/test_httpdocs_relink.py` is an offline pytest suite using only
`.example`/`.example.test` hosts. From `scripts/httpdocs-relink`:

```bash
run-gate suite
```

The lane runs in `tester-unified` (see `run-gate.toml`).
