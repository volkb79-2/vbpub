# The full-site archive route

Written 2026-12-17. **Documentation only:** no `wpsalvage` verb reads an archive, and
this page does not add one (see [What this does not change](#6-what-this-does-not-change)).

`wpsalvage` is a crawler. Everything it learns, it learns over HTTP from the origin.
That is sufficient for content and for static assets, and it is structurally
insufficient for a WordPress theme — which is why a site with WP **admin** access
should take a full-site archive instead. An archive is strictly more input than a
crawl or a WXR can produce.

## 1. Why a crawl cannot recover a theme

WordPress serves its PHP by **executing** it. The theme's source is never on the wire,
so no crawler — `wpsalvage` or any other — can obtain it. Measured on one real origin
during the 2026-12-17 salvage:

| requested path | status | body |
|---|---|---|
| `/wp-content/themes/<theme>/functions.php` | `200` | **0 bytes** |
| `/wp-content/themes/<theme>/index.php` | `500` | — |
| `/wp-content/themes/<theme>/page-templates/page-front.php` | `500` | — |
| `/wp-content/themes/<theme>/style.css` | `200` | the CSS, in full |

Templates come back empty or as a server error; static assets (CSS, JS, images) come
through normally. A crawler-only salvage of that site therefore produced **0 PHP files**:
no `functions.php`, no template, no hooks, no filter behaviour. The conclusion "the
theme's PHP is unrecoverable" is correct — **for a crawl**, and only for a crawl. It
stops being true the moment the operator has admin access, because the archive route
below never asks the web server for the file.

## 2. A WXR is content, not a site

`wpsalvage export-wxr` writes a WordPress eXtended RSS document: posts, pages, terms,
and attachment URLs (an importer re-fetches those binaries over HTTP). It carries no:

- **site options** — `show_on_front` / `page_on_front` (which page *is* the front page),
  `permalink_structure`, `blogname`;
- **theme** — neither the files nor `template` / `stylesheet`;
- **plugin settings** — the active plugin list and each plugin's option rows.

A WXR can restore a site's content. It cannot restore its presentation. That is not a
defect in the exporter; it is what the format is.

## 3. What a full-site archive carries (measured)

One All-in-One WP Migration `.wpress` archive, taken from the same site with **WordPress
admin login only** — no SSH, no filesystem access, no database access — measured
2026-12-17:

| group | measured |
|---|---|
| theme files | **657**, of which **244 `.php`** (parent theme and child theme) |
| plugin files | **954** files, **7** plugins |
| uploads | **46** assets |
| language files | **130** |
| `database.sql` | **1.48 MB**: 14 tables, **460** `wp_options` rows, 270 posts |
| total entries | **1,792** |

Those are the three things neither a crawl nor a WXR can supply:

1. the **theme source** — the whole theme, both parent and child;
2. the **plugins** and their files;
3. the **options table** — front page, permalinks, theme mods, plugin configuration.

`database.sql` deliberately has no `wp-config.php`: the origin host's database
credentials and salts are absent, so an import keeps the receiving instance's own
secrets rather than inheriting the old ones.

## 4. Two routes, both through wp-admin

Prerequisite: a WordPress **administrator** login. In both routes the login is enough —
the plugins run inside WordPress, so no FTP, SSH or database credential is needed.

### Route A — All-in-One WP Migration and Backup (preferred)

1. Sign in at `https://example.org/wp-admin/`.
2. **Plugins → Add New** → search for **All-in-One WP Migration and Backup** → install
   and activate.
3. **All-in-One WP Migration → Export → Export To → FILE**.
4. Download the resulting `<archive>.wpress`.

That single file is the database, the theme, the plugins and the uploads.

### Route B — UpdraftPlus

1. Same admin login; **Plugins → Add New** → **UpdraftPlus** → install and activate.
2. **Settings → UpdraftPlus Backups → Backup Now**, ticking **database**, **files**,
   **themes**, **plugins** (and uploads), then download the set from **Existing
   backups**.

UpdraftPlus splits the backup into several files instead of one; together they cover
the same ground.

### When a full export is blocked

Some hosts cap upload size, PHP memory or execution time, and a full-site export fails
on a large installation. UpdraftPlus with a **smaller set — database plus themes** —
still gets the two things a WXR cannot: `wp_options` and the theme's PHP. Excluding
plugins and uploads is an acceptable reduction, not a failed backup.

If plugins cannot be installed at all (common on managed hosting), the built-in
**Appearance → Theme File Editor** displays the source of every file in the active
theme (and, via its dropdown, the child theme), and **Settings → Permalinks /
Reading / General** show the option values. Copying those out by hand is a manual
fallback; it costs a page-by-page read of the editor, but it is still more than a
crawl can see.

## 5. An archive can be faithful and still broken

Never read "archive" as "healthy". The measured `.wpress` above shipped a complete
theme while its own `wp_options` said `template=''` and `stylesheet=''` — no active
theme — and `active_plugins` was `a:0:{}`, no plugins active. Its `package.json` meanwhile
named the theme and the plugins, and a recon on 2026-12-11 proved that theme *was*
live. The site had been deactivated (likely someone troubleshooting a fatal
`undefined function` in the parent theme's front-page template) between the recon and
the export, and it was still broken when it was archived.

So the honest claim is: **an archive restores the site as it was — including as broken
as it was.** It can contain a contradiction between its own files and its own database
and preserve both faithfully.

The rule that follows is for whoever consumes the archive: **report what the import
actually got** — theme present or absent, plugin count, options rows found — rather
than assume coherence because the files are there. Reconstructing the *intended* site
(set `template`/`stylesheet`/`active_plugins` from the archive's `package.json`) is a
different operation from a faithful import; both are legitimate, they produce different
sites, and the choice belongs behind an explicit option, never a silent default.

## 6. What this does not change

- **`wpsalvage` does not read `.wpress` files or UpdraftPlus sets.** The archive route is
  out of band: the operator obtains the archive through wp-admin, and a consumer (a
  restored WordPress instance, or whatever imports the archive) is a different tool.
- **The crawl path's limits stand.** On a site with no admin access, a crawl is what
  remains available, and it still cannot see PHP source. Nothing on this page softens
  that.
- **An archive is a better input, not one `wpsalvage` consumes.** When you can obtain one,
  it is stronger evidence than a crawl or a WXR — but it is material for the operator
  and for a WordPress-side consumer, and it lives outside the salvage pipeline.
