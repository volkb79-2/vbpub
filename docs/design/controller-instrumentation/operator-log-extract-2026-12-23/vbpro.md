

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 1 section(s) from the intelligent pass.

## 2026-12-18T10:30Z — operator: full vbpro repo sweep, history clean, and the MSI route

Verbatim excerpt: "`the repo has no releases, you can do that` [rewrite history] ... what is more
concerning is that there maybe other files/data commit from other proejcts in vbpro which need:
- removal from git history/commit - refactor into a safe demo `.sample.` file, e.g.
`config.sample.toml` - create/update `.gitignore` for live config e.g.
`/workspaces/vbpro/awscheck/config.toml`. also generated content like `awscheck/instances.txt`
should not be comitted. run a thorough check for the whole vbpro repo and refactor things,
clean git side. lets work on the wrapper/transform that configures at install — my
recommendation or custom clients afterwards, whatever solves my msi issue (install as service
with my settings and connect to my host). FYI there is no main controller. it is just us and
some sibling sessions for other projects"

Follow-up verbatim: "make it `fapi_email_service.sample.ini` to keep the extension in place correctly."
(-> sample files keep the REAL extension: `<name>.sample.<ext>`)
Follow-up verbatim: "`Two secrets survived...` which are those? consider refactoring to externalize
to config file" (-> done: both now read git-ignored config files; done, not env-only.)

DERIVED / BINDING for this role:
1. Rewrite history freely in vbpro (no releases, no consumers). Done + verified on a fresh clone.
2. **The four leaked credentials MUST BE ROTATED** — the operator still has to do this (AWS key,
   fapi api_key, webLog API key). Removing them from history does not undo exposure.
3. Live config pattern everywhere: `<name>.<ext>` git-ignored + `<name>.sample.<ext>` committed.
4. Generated output (e.g. `instances.txt`, `swap_benchmark_results/`) is never committed.
5. NO main controller exists — this session reports to the operator directly; no MAIN line.
6. NEXT PRODUCT UNIT: MSI — install as a service, with our settings, connecting to our host;
   wrapper/transform OR custom clients, whichever actually solves it. (U1, was blocked, now unblocked
   in direction; the mechanism still needs the U0 investigation before implementation.)
