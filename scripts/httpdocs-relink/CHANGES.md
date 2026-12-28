# httpdocs-relink changes

## 0.1.5

- Raw-text `<script>`/`<style>` bodies and `.js`/`.mjs`/`.cjs` JS string
  literals: markup-shaped domain-bound tags written with one level of
  backslash-escaped attribute quotes (`\"`/`\'`) are classified like their
  unescaped counterparts — manual `domain-bound` and left untouched in both
  modes, with the raw-text hint for raw-text bodies and a JS-string hint for JS
  files. Tag-shaped domain-bound constructs in JS string literals (escaped or
  unescaped quotes) are always manual `domain-bound`, including with
  `--new-domain`; plain JS URL literals and comment/plain-code URLs remain
  ordinary `content` rewrites.
- `</script/>` now closes `<script type="application/ld+json">` spans, aligned
  with the raw-text close, so a following raw-text script body or plain markup
  is no longer suppressed by an over-long ld+json span.
- Raw-text embedded-tag detection is a linear pre-pass per raw-text body (and
  per JS file) with interval lookup per URL, instead of a backward search that
  re-parsed tags for every URL.

## 0.1.4

- Raw-text bodies containing markup-shaped domain-bound references (for example a
  canonical link or `og:url` meta emitted from a `<script>`/`<style>` string) are
  reported as manual `domain-bound` and left untouched instead of being
  root-relativised; with `--new-domain` they are also reported manual rather than
  rewritten, a deliberate conservative change versus 0.1.3's base behaviour.
- `</script/>` and `</style/>` close raw-text blocks instead of running raw text
  through the following markup to EOF.

## 0.1.3

- Explicit-state markup tokenizer: `<!--`/`<![CDATA[` interiors no longer open attribute-quote state or hide real tags, declarations `<!...>`/`<?...>` are skipped, `<script>`/`<style>` bodies are raw text, over-long tags stop at the `MAX_TAG_BYTES` cap, and unquoted self-closing attributes no longer keep a trailing `/`.

## 0.1.2

- Quote-aware tag/LD-script scanning (`>` inside quoted attributes), `axios.<method>(...)` and nested template literal detection, and quoted `+` no longer counted as fetch concatenation.

## 0.1.1

- Cross-line tag/JSON/template/fetch context (conservative manual when unprovable), leading-slash collapse, exclude `--new-domain` from third-party/mixed-content, README alignment, remove no-op `--json`.

## 0.1.0

- Initial generic stdlib-only scanner/converter for absolute own-host links in
  httpdocs/webroot trees: root-relative content rewrites, canonical/domain-bound
  rewrites via `--new-domain`, untouched third-party origins, manual-check
  reporting for server config/PHP/JS/runtime/database content, per-file
  human-readable change log and deterministic JSON report, symlink/encoding/size
  safety, atomic apply with first-run backups.
