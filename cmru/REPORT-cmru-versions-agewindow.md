# REPORT — CMRU `versions`: tag-cap filter, per-target age window, refusal remediation text

Worktree `/workspaces/vbpub/.worktrees/cmru-versions-agewindow`, branch
`cmru-versions-agewindow`, base `b9c401dec`, scope `cmru/` only.

Chain: `cmru-agewindow-20261204-y1` (KI-123), `-y2` (KI-229 plumbing + KI-230), this run
`-y3` (docs, backlog, report). The three code packages were done and lane-green before this
run; this run did not re-implement or re-verify them, it only documented, closed and reported
them, per the controller amendment.

## Commits since base

| Commit | What |
| --- | --- |
| `bb38ecaeb` | fix: filter OCI tag pages against the target template (KI-123) |
| `7b0111124` | test: per-target age window, red first (KI-229) |
| `4ac345491` | feat: resolve each target under its own effective age window (KI-229) |
| `80708bc27` | test: give the two age-window targets their own release history |
| `4c77247b3` | test: cover the resolver guard on a target age window |
| `0f95b96e1` | test: cover the refusal's remedies, red first (KI-230) |
| `8ff5ad8fb` | feat: make every age-window refusal say how to proceed (KI-230) |
| `98e3ad839` | docs: specify the per-target age window and the refusal's content (this run) |
| `7c4e04d0d` | docs: close KI-123, KI-229 and KI-230 in the backlog (this run) |
| `7e289841a` | docs: scope the eligible-from requirement to a named candidate (this run, self-review fix) |

## Task 1 — KI-123, filter OCI tag pages against the target template

Changed (`bb38ecaeb`):

- `cmru/src/cmru/version_registry.py:28-35`: `MAX_REGISTRY_ITEMS = 5000` stays for the Go proxy
  and the unfiltered listing; `MAX_OCI_TAG_MATCHES = MAX_REGISTRY_ITEMS` is the ceiling the OCI
  resolve path uses, defined on MATCHES.
- `version_registry.py:624-671` `_OCIClient.iter_pages()`: yields raw pages. Paging safety is
  unchanged from the old `tag_list` body — 100-page limit (`:641-642`), the `last=`/origin/path
  comparison on the `Link` header (`:652-665`), the redirect-origin refusal
  (`:657-662` — `_origin` raises inside the `next_url` parse and is re-raised as the
  unsafe-pagination error), the empty-list error (`:670-672`).
- `version_registry.py:848-865` `oci_matching_tag_count()`: pages the listing and counts matches
  without fetching manifests; this is the measurement the refusal uses.
- `version_registry.py:868-887` `_collect_oci_matches()`: filters each page against the compiled
  template + constraint as it arrives and is the ONE enforcement point of
  `MAX_OCI_TAG_MATCHES` (`:880-884`).
- `version_registry.py:674-681` `tag_list()`: kept for an unfiltered caller, with its own raw-tag
  `MAX_REGISTRY_ITEMS` guard. It is not on the resolve path.

The `:833-834` duplicate "too many matching tags" check that `oci_candidates` used to run after
the whole list was in memory is gone; there is one ceiling, in `_collect_oci_matches`, with one
message.

**Decision where the brief left room:** the ceiling lives in `version_registry` as
`MAX_OCI_TAG_MATCHES` (a named module constant, monkeypatchable in tests), and it is applied in
`_collect_oci_matches`, i.e. the matched set, because that is the set whose manifests a resolve
would fetch. The matcher is not passed into the listing; the listing yields pages and every
consumer builds its own matcher, which keeps `iter_pages` a pure paging seam.

**Optional follow-up, suggestion only — not implemented:** Docker Hub's v1 API sorts and narrows
(`?ordering=last_updated` newest-first, `?name=<substr>`), so a Hub-only newest-first scan could
often find an age-eligible match on the first page instead of paging all 9357. I did not add it:
it is a Hub-specific path in a package that must stay generic, and the page-time filter already
unblocks the motivating case. A generic improvement of the same kind would be to order the
candidate scan by parseable version (already done in `oci_candidates` for the cutoff path) rather
than by registry listing order, which the OCI `tags/list` spec does not guarantee.

## Task 2 — KI-229, per-target `age_window_days`, `0` = no minimum age

Changed (`4ac345491`, tests `7b0111124`/`80708bc27`/`4c77247b3`, docs `98e3ad839`):

- `cmru/src/cmru/version_config.py:246-252`: `[versions].age_window_days` — a project or root
  value must be a positive integer. `:269` adds `age_window_days` to the target's allowed keys
  (so it is not smuggled past the unknown-key rejection: the key is declared, and anything else
  still exits 2). `:276-279` validates a target value as an integer `>= 0`, refusing booleans
  (`isinstance(x, bool)` is checked first) and negatives; `:328` stores it.
- `versions.py:526-543` `_target_age_window()`: the resolver's second lock behind the grammar;
  keeps refusing a value the grammar would have refused.
- `versions.py:1044` in `_resolve_targets()`: the effective window is computed per target and
  passed to `_resolve_target`, so `_resolve_all_targets` (`:2487`) no longer hands every target
  the project's window.
- `versions.py:736-737`: `no_minimum_age` and the cutoff rule. At `0` the cutoff IS the resolution
  instant, so every candidate is eligible and the comparison is skipped — rolling (`:750`),
  override (`:780-782`) and SemVer (`:816-821`) alike. The record still carries a real
  `age_cutoff` and a real rolling digest.
- `versions.py:909` / `:1156`: `age_window_days` is in the result record, so it reached the then-current
  `check --json` interface (renamed `preview --json`).
- `versions.py:1574-1579`: the resolve report's `AGE WINDOW` column prints the applied window as
  `<n>d`, so a `0` is visible in review.
- `versions.py:1043-1047`: `_ResumeStore.fingerprint` (`:980-982`) is called with the EFFECTIVE
  window, so editing a target's window invalidates its cache entry.

**Decision where the brief left room:** a project-level (and root-level) `age_window_days = 0`
is **refused**. Rationale: it would exempt every external target of that scope at once, which is
exactly the rule the operator decision restricts to a target. This is stated in SPEC S2.7, in the
DESIGN-GUIDE section, in CONSUMERS and in the backlog entry. The grammar already encoded it; the
docs now say so.

## Task 3 — KI-230, a refusal that says how to proceed

Changed (`8ff5ad8fb`, tests `0f95b96e1`, docs `98e3ad839`):

- `versions.py:690-721` `_too_young_error()` — the ONE refusal builder; it appends
  `_age_evidence_warning` verbatim as the message's tail, so the Go `.info` and OCI-created
  warnings still appear.
- `versions.py:598-605` `_eligibility_text()` / `:582` `_eligible_from` / `:587-590`
  `_days_remaining` (ceil division, so a refusal is never "0 days away").
- `versions.py:608-687` `_age_window_remedies()`: the ordered remedy list with the values to
  write. It emits (1) for a rolling target, pin a literal versioned tag plus
  `newest age-eligible tag: …` when cheaply known (or an explicit "no age-eligible tag is known
  from this scan" instead of inventing one); (2) SemVer advice — for a rolling literal with a
  derivable `{version}` template it is gated on `_oci_match_cap_status()`
  (`versions.py:565-580`): `under` → recommend with the exact template and the measured count;
  `over` → state that SemVer is unavailable, print the count and the ceiling, and recommend
  narrowing the constraint/template instead; `unknown` → say the listing could not be read and
  that SemVer is therefore not recommended; a rolling literal with no derivable template →
  state that no template can be derived and name the ceiling to stay under; a target that
  already IS SemVer → keep its template and advise widening the constraint; any non-OCI source
  or aligned target → no tag template exists, so no SemVer remedy is printed at all
  (`versions.py:635-637`); (3) per-target `age_window_days` with `0` and the own-vs-external rule
  and the window this target currently uses; (4) the override statement — "not supported for
  rolling selection; it is for SemVer selection" for rolling, "supported here" for SemVer.
- Call sites: `:757` (rolling), `:846` (SemVer no eligible version), `:867` (aligned; remedies
  only — see the self-review below).
- `_oci_match_cap_status`'s `"unknown"` status is reachable only from a `RegistryError` while
  reading the listing, never as a fallback for a failed comparison.

**Decision where the brief left room:** the cap status is measured on demand
(`oci_matching_tag_count`) only when a refusal is being built, so a successful resolve pays
nothing. `"no-template"` is a distinct status from `"unknown"`, so a non-derivable rolling tag
never claims a listing failure it did not have.

## Task 4 — KI-232, files only

Left untouched: its status row and entry are byte-identical to `b9c401dec` (verified by
diffing the backlog against that commit and grepping the diff for `KI-232` — no lines). No exit
code changed, no first-failure abort changed. Its exit-code classification and one-run reporting
are the next package.

## Docs in lockstep (`98e3ad839`, `7e289841a`)

- `cmru/docs/SPEC.md` S2.7 (`:2222` region): the `[versions]` grammar now states that a
  project/root `age_window_days` is a positive integer and a target may declare `>= 0`, with `0`
  meaning no minimum age; the cutoff paragraph (`:2241` region) states the per-target resolution
  order, that `0` makes the cutoff the resolution instant and skips the comparison in the SemVer,
  rolling and override paths, that the applied window is recorded and printed, and the
  refusal's required-content list. The required-content list was then narrowed
  (`7e289841a`) — see the self-review.
- `cmru/docs/DESIGN-GUIDE.md` (`:17-35` region): a new subsection
  "The window covers external tools, not our own releases" states the operator rule — own tools
  and releases are supposed to be the latest, the 14-day window applies to external tools by
  default, and an own artifact opts out explicitly with `age_window_days = 0` — and why there is
  no origin heuristic. The refusal paragraph gains the one-message/remedy statement.
- `cmru/docs/CONSUMERS.md` ("Using a supply-chain age window"): a worked mixed example (an
  external npm target on the inherited 21-day window and an own rolling image at
  `age_window_days = 0`), that a project-level `0` is refused, where the applied window is
  visible, and the refusal-content summary.
- `cmru/CHANGES.md` `[Unreleased]`: one `feat(cmru)` entry covering KI-123, KI-229 and KI-230,
  placed inside the pending-release-notes region so the existing validator still finds the
  canonical `## [Unreleased]` section above the history marker.

**Oracle handling:** the new CONSUMERS example is a plain fenced fragment (```` ``` ````), not a
```toml``` block, so `tests/test_docs_config_examples.py:125`'s
`{"README.md": 0, "DESIGN-GUIDE.md": 0, "CONSUMERS.md": 6}` pin stays at 6 unchanged — verified
by counting ` ```toml` occurrences after the edit. `:175`
`test_version_policy_vocabulary_is_documented` still finds `age_window_days` and
"age-window refusal" in the DOCS corpus, and "timestamp exactly at the age cutoff is eligible"
in each of README/DESIGN-GUIDE/CONSUMERS (that sentence was not touched anywhere).

## Backlog (7c4e04d0d)

`cmru/KNOWN_ISSUES_TODO_BACKLOG.md`: status rows for KI-229, KI-230 and KI-123 now read
`FIXED IN THIS BRANCH` with the code commit, the test commits, the docs commit and the lane
binding; each entry's `**Status:**` paragraph records what was built and cited by file:line.
KI-123's "fix in flight" heading wording was corrected to say the decision is implemented. The
KI-123 entry also records the one remaining raw-tag guard (`tag_list()`), so the document does
not claim a single global ceiling the code does not have.

## Self-review of the whole branch (`git diff b9c401dec..HEAD`)

Looked at as a reviewer, not as the author.

Found and fixed:

1. **SPEC claimed more than the code does.** The required-content list said every age-window
   refusal states `eligible from <timestamp> (<n> days remaining)`. The code emits it at
   `versions.py:709` (rolling) and `:845` (SemVer), but the aligned no-shared-version refusal
   (`:867`) has no single failed candidate and reports the per-source facts plus the remedy list.
   `7e289841a` scopes the requirement to refusals that name one failed candidate and states what
   the aligned one reports instead.
2. **A backlog sentence overstated the ceiling.** My first KI-123 status text said there is "one
   ceiling" for the module, but `tag_list()` still guards raw tags with `MAX_REGISTRY_ITEMS`.
   Corrected in `7c4e04d0d` before committing that paragraph's final form: the entry now says the
   resolve path's ceiling is on matches and that `tag_list()` keeps its own raw guard and is not
   on the resolve path.
3. **This report attributed a sub-lane's test count to the whole suite** — name-for-object, the
   same shape `AGENTS.md` warns about. The only pytest summary line in the lane log
   (`520 passed in 59.32s`) belongs to the `release-preconditions` sub-lane
   (`test_release_gate*.py`, `test_project_fixture.py`, `tools/test_mutation_campaign.py`), not to
   `pytest tests`. Fixed in `847439dd7`: the table carries the assay verdict's R0/R1 per run, and
   a paragraph states which artefact certifies the suite and that no whole-suite item count is
   visible from the cockpit, because the assay sub-lane's pytest output is preserved only on the
   gate host.
4. **This report named an uncovered line it could not see.** The `bb38ecaeb` red run's log this
   cockpit can read says only `FAIL/UNCOVERED_LINES (exit 1)`; the specific line is named in the
   host-side lane log. Fixed in `5ded76716`: the paragraph states what the readable evidence
   proves and does not name the line.
5. **The report claimed a red run that is not bound to its commit.** No lane run in the log
   directory carries `run-gate.commit=0f95b96e1`. The paragraph now says so and attributes that
   red evidence to the predecessor's record (priming §6, `5 failed / 6455 passed`) rather than to
   anything I observed.
6. **Head-dependent report text.** The table's final row pointed at "the final head below", which
   went stale on the next documentation commit. Fixed in `5116f1680`: each row binds its own
   commit and the file contains no head-dependent sentence.

Checked and left as they are (recorded, not fixed):

- `AGE WINDOW` column width is not pinned by any test. It is an open reviewer nit
  (`priming §8`); I did not touch the renderer, so I did not chase it.
- The aligned refusal prints the remedy list but not `eligible from`. That is now the documented
  contract (see fix 1), not a defect: "no version shared by every source" has no single candidate
  to become eligible.
- `newest_eligible_tag` is always `None` at the call sites, so the rolling "pin a literal versioned
  tag" remedy always says "no age-eligible tag is known from this scan". That is honest (the
  rolling path deliberately queries one manifest and never pages the listing) and the message
  says exactly that rather than inventing a tag. The parameter exists so a future cheap source
  can fill it.
- Every name a test or doc mentions exists: `_target_age_window`, `_target_sources`,
  `_resolve_targets`, `_resolve_all_targets`, `_rolling_semver_template`,
  `_oci_match_cap_status`, `_eligible_from`, `_days_remaining`, `_count_label`,
  `_eligibility_text`, `_age_window_remedies`, `_too_young_error`, `iter_pages`, `tag_list`,
  `oci_matching_tag_count`, `_collect_oci_matches`, `MAX_OCI_TAG_MATCHES`,
  `MAX_REGISTRY_ITEMS`, `age_window_days` — all grepped in `src/cmru/`.
- The CONSUMERS example's target ids fit the shipped identifier grammar
  (`version_config.py:25` `^[A-Za-z0-9][A-Za-z0-9_.-]*$`), and the section anchor
  `#the-window-covers-external-tools-not-our-own-releases` resolves under
  `test_cross_document_links_resolve`'s slug rule.
- Nothing outside `cmru/` changed: `git diff b9c401dec..HEAD --stat` lists only `cmru/` paths.

## Gate evidence

The lane judges a COMMIT, so every run is bound to a sha. The command, from
`/workspaces/vbpub` (never from the cockpit, never a bare `pytest`;
`cmru tester-gate` is cockpit-impossible — no Docker socket, and bare `pytest` dies in
`process_guard` on `/proc/5/task`):

```
CONTROLLER_REMOTE_GATE_HOSTS="v1001 r1002" scripts/controller/remote-gate.sh r1002 cmru r0-r1 <full-sha>
```

The lane runs `/opt/tester-venv/bin/python -m pytest tests -q
--ignore=tests/test_w3_prep_changelog_preflight.py --cov=src/cmru --cov-branch
--cov-report=json:coverage.json` (`argv_modified: false`), which is what `cmru/cmru.toml`
`[steps.run-tests]` names.

| Run | Bound commit | Lane verdict | R0 | R1 (assay verdict) |
| --- | --- | --- | --- | --- |
| `rgw-r0-r1-20261204T074255-r1002` | `98e3ad839a9dea04f7c1fd93ed446a3e763381f5` | PASS | PASS | PASS — 100.0 %: 17824/17824 lines, 7466/7466 branches |
| `rgw-r0-r1-20261204T075625-r1002` | `7c4e04d0d46860a98fe8302b5ace499399215ce7` | PASS | PASS | PASS — 100.0 %: 17824/17824 lines, 7466/7466 branches |
| `rgw-r0-r1-20261204T081607-r1002` | `25c4ea6664f1f04f449909fddce675eb658e706e` | PASS | PASS | PASS — 100.0 %: 17824/17824 lines, 7466/7466 branches |
| `rgw-r0-r1-20261204T084138-r1002` | `843c7ff736654422a1446ccdd7ac11901aaf8593` | PASS | PASS | PASS — 100.0 %: 17824/17824 lines, 7466/7466 branches |
| `rgw-r0-r1-20261204T085620-r1002` | `847439dd7b4e09ab77cd27be795ca05d78690640` | PASS | PASS | PASS — 100.0 %: 17824/17824 lines, 7466/7466 branches |

**What certifies the tests, stated exactly.** The lane's own log contains ONE pytest summary
line, `520 passed in 59.32s`, and it belongs to the `release-preconditions` sub-lane, whose
collected 520 items are `test_w3_prep_changelog_preflight.py`, `test_release_gate*.py`,
`test_project_fixture.py` and `tools/test_mutation_campaign.py` — not the whole suite. The whole
suite's pass/fail is certified by the `assay-r0-r1` sub-lane's verdict JSON, which reports
`exit_code: 0`, `R0 PASS` and `R1 PASS` at `fail_under: 100.0` with `executable: 17824` lines
covered 17824 and 7466/7466 branches over `mode: whole_target` targets; that lane runs
`/opt/tester-venv/bin/python -m pytest tests -q --ignore=tests/test_w3_prep_changelog_preflight.py
--cov=src/cmru --cov-branch --cov-report=json:coverage.json` (`argv_modified: false`), which is
what `cmru/cmru.toml` `[steps.run-tests]` declares. I did not reproduce a whole-suite test COUNT
from this cockpit: the assay sub-lane's pytest output is preserved only on the gate host
(`/tmp/run-gate/lanes/…`), and the collected job log carries only its verdict, so the counts
above are the coverage counts the verdict states, not a test item count. (A first draft of this
report called 520 the suite's count; that was the `release-preconditions` sub-lane's).

**Red-first evidence, read from its own bindings.** `bb38ecaeb` (KI-123) ran
`rgw-r0-r1-20261204T045021-r1002` and returned `cmru-r0-r1: FAIL/UNCOVERED_LINES (exit 1)`:
the assay lane refused that commit because part of the new code was not reached by the tests that
existed at it. Which line is named only in the host-side lane log
(`/tmp/run-gate/lanes/assay-r0-r1/587e816bbe4ed7d10fcf659fa707df5b.log`), which is not readable from
this cockpit, so this report does not name it. `7b0111124` (KI-229 tests, red first) ran
`rgw-r0-r1-20261204T050815-r1002` and the `assay-r0-r1` sub-lane exited 1 against the product code
it was about to get. `4c77247b3` and `8ff5ad8fb` ran green (`…T054404-r1002`, `…T071654-r1002`).
No lane run is bound to `0f95b96e1` (KI-230's red-first test commit): the predecessor's red run
for that pair is not in this log directory, so its red evidence is the predecessor's record in
priming §6 (`5 failed / 6455 passed`), not mine — I did not re-derive it and do not claim to have
seen it.

The verdict JSON for the last run carries
`"commit": "25c4ea6664f1f04f449909fddce675eb658e706e"`, so it is bound to the head of this
package and not to another session's lane in the shared log directory (the fourth run below is
the same head after this report row was added).
`7c4e04d0d` added no executable line (backlog only), so its R1 numbers are the same as
`8ff5ad8fb`'s. Each row binds its own commit. Every commit after a tabulated run in this
package is documentation-only (no executable line), so it cannot change R0/R1. The final head
of the chain is verified by one more `r0-r1` run whose run id and `run-gate.commit=` binding are
quoted in the hand-back to the controller, because a report commit moves the head each time it
is amended.

## Reproduced figures against the real registry (2026-12-04, from this cockpit)

I reproduced the KI-123 motivating numbers live rather than repeating the backlog's.

- Docker Hub v1 (narrowing rail): `GET https://hub.docker.com/v2/repositories/library/node/tags?page_size=1`
  → `{"count": 9357}`; `...?name=slim` → `{"count": 2898}`, 100 results per page.
- OCI registry (the path cmru actually uses): bearer token from
  `https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/node:pull`,
  then `https://registry-1.docker.io/v2/library/node/tags/list?n=1000` following the `Link: …;
  rel="next"` header → **10 pages, 9357 raw tags**, matching the backlog's measurement.
- Template and constraint applied to that real listing: `tag = "{version}-slim"` matches 1079
  tags; with `constraint = ">=26,<27"` (semver precedence on the leading version) it matches
  **36** tags. `MAX_OCI_TAG_MATCHES` is 5000, so the ceiling is nowhere near — this is the case
  the old code refused with `OCI registry listed more than 5000 tags for library/node`.
  The `36` is my own count of a real listing; it is an order-of-magnitude fact, not a pinned
  test value (the tests use fake pages).

## What only a VM or a real host can prove

- The live `cmru versions resolve` for `nyxloom` against the real registries (the 429/rate-limit
  path, the real `docker.io/library/node` paging, the real `ghcr.io` own-image rolling tag).
  The registry reads above are plain HTTP probes from the cockpit, not a cmru resolve through the
  gate environment.
- That the operator's `oci.mdt-base` target actually resolves with `age_window_days = 0` in
  `nyxloom/cmru.toml` — that config file is outside this package's scope and was not touched.
- Anything about the R2 mutation campaign: `r2` was not run for this package (lanes are `r0-r1`).

## Outcome

Per task: Task 1 done (`bb38ecaeb`, documented); Task 2 done (`4ac345491` + tests + docs);
Task 3 done (`8ff5ad8fb` + tests + docs); Task 4 correctly untouched. Docs, backlog and this
report are this run's additions, all lane-green.
