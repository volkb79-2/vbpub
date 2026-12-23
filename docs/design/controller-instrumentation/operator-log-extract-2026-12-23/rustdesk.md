# rustdesk: 2 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-12-18T~13:00Z — rustdesk: JS-blocked clients and the MSI import phrase (operator, verbatim)

"`says "Download starts automatically" — and there is no <script>, no refresh, no auto-trigger
anywhere in the HTML` - can it work if the client blocks javascript? maybe we should place a
additional direct download link? of course it should still go through the download cache and get
the enhancced filename. / for the msi we should encode config export/import phrashe into the
filename instead. copy-paste a single value and `import` is more convinient to the user. can you
reverse engineer this / create this dynamically like rustdesk does it based on host and key? i
added `config_import_phrase` to the `settings.ini` that fits the set values there. / i have been
running this manually before on `rd.vxxu.de`. once you have a tls-edge compatible version, you can
run and test it againt public endpoints on this host. keep i suggest you keep `rd` for simplicity
for the external host/subdomain. / if you have a better idea that running gunicorn or other
suggestions for improviement i am open ears. / planned directory structure looks good."

DERIVED: (a) the page must not CLAIM an auto-start it never performs; a JS-blocked client needs a
direct link that still goes through the cache and keeps the crafted filename. (b) The MSI carries
config as a one-paste IMPORT PHRASE, not in the name — reverse-engineered and PROVEN 8/8 under
real rustc; generated from host+key at request time, never read back. (c) Test against public
endpoints on THIS host. (d) `rd` stays the subdomain.

## 2026-12-18T~12:40Z — rustdesk: two answers to AskUserQuestion (verbatim selections)
- Install shape: "1, keep alternatives for later if test fails"
- Bad config: "3, user should still get the latest usable artifact"
DERIVED: DEC-005. These were previously held ONLY in STATE.md prose and in the test assertions.

