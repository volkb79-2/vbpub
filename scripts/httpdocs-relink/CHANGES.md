# httpdocs-relink changes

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
