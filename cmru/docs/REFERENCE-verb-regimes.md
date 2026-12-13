# Reference — verbs, version records, and aligned targets

This reference answers two narrow questions that the design and survey leave implicit: which
version record each shipped verb reads or writes, and how `mode = "aligned"` overlaps with
`pwmcp/scripts/resolve-playwright-version.py`. The regimes themselves are defined in
[DESIGN-build-release-regimes.md](DESIGN-build-release-regimes.md), and the consumer inventory
remains in [SURVEY-consumer-regimes.md](SURVEY-consumer-regimes.md).

## Verb-to-record table

“Record” below means the target's committed `resolved` table, including its optional
`resolved_regime` (`cmru/docs/SPEC.md:2339-2347`). A legacy record without that field has no
established regime and is not to be treated as `released` (`cmru/docs/SPEC.md:2342-2344`).

| Verb | Reads which record | Writes a regime? | Refreshes the record? | Refuses on what |
|---|---|---|---|---|
| `build` | Whichever committed version inputs the project's build steps consume. CMru's build command itself does not choose a released/dev-build record; it runs `prepare`, `run-tests`, and the declared build step in a snapshot of HEAD or origin/main (`cmru/docs/DESIGN-GUIDE.md:13-18`, `cmru/src/cmru/cli.py:3317-3339`, `cmru/src/cmru/cli.py:6411-6491`). | No. It has no version-resolution path (`cmru/docs/SPEC.md:103-107`, `cmru/docs/SPEC.md:2414-2416`). | No (`cmru/docs/SPEC.md:103-107`). | No regime refusal. Selected-project uncommitted paths are refused unless `--allow-uncommitted`, because the build would silently omit them (`cmru/src/cmru/cli.py:6441-6453`). |
| `release` | The committed `resolved` tables at the release transaction's base; it checks the regime of selected internal OCI targets and does not select a different record by regime (`cmru/docs/SPEC.md:2396-2400`, `cmru/docs/SPEC.md:2418-2420`, `cmru/src/cmru/cli.py:8249-8258`). | No. `--allow-dev-versions` records the operator's exception in output only and does not mutate the record (`cmru/src/cmru/cli.py:8313-8327`). | No by default (`cmru/src/cmru/cli.py:8128-8134`, `cmru/src/cmru/cli.py:8484-8488`). | A selected internal OCI target with `resolved_regime = "dev-build"` is refused unless `--allow-dev-versions` (`cmru/src/cmru/cli.py:8297-8327`). An external target with that regime does not require the override (`cmru/docs/SPEC.md:2399-2400`). |
| `release --resolve-versions` | No prior committed record is an input to selection. It starts from the untouched committed release base and resolves anew, though the selected config must itself be tracked at that base (`cmru/src/cmru/cli.py:8135-8189`). | Yes: `released`, because it invokes `cmru versions resolve` without `--dev-build` (`cmru/src/cmru/cli.py:8175-8186`, `cmru/src/cmru/versions.py:3706-3709`). | Yes. It resolves, stages changed inputs, and commits them to the release candidate (`cmru/src/cmru/cli.py:8193-8201`). | Dirty candidate, moved base, external config, config absent from the committed base, `--resume` (`cmru/src/cmru/cli.py:8135-8174`, `cmru/src/cmru/cli.py:9658`), and every refusal from the nested resolution. |
| `versions resolve` | No committed record supplies the selected version: it resolves from declarations (`cmru/src/cmru/versions.py:842-858`, `cmru/src/cmru/versions.py:992-1054`). A narrowed resolve merges selected records while preserving the rest (`cmru/docs/SPEC.md:106-107`, `cmru/src/cmru/versions.py:3474-3480`). | Yes: `released` by default (`cmru/src/cmru/versions.py:3706-3709`, `cmru/src/cmru/versions.py:1119-1128`). | Yes: it writes the selected `resolved` tables and native outputs after every target resolves (`cmru/src/cmru/versions.py:3392-3395`, `cmru/src/cmru/versions.py:3474-3537`). | No candidate satisfying `constraint` or no version shared by aligned sources exits 2; an age-only refusal exits 4; registry limiting exits 5 (`cmru/src/cmru/versions.py:1017-1046`, `cmru/src/cmru/versions.py:3631-3643`, `cmru/docs/SPEC.md:3244-3253`). |
| `versions resolve --dev-build` | Same declaration-driven resolution as `versions resolve`; the prior committed regime is not consulted to decide the new one (`cmru/src/cmru/versions.py:3560-3564`, `cmru/src/cmru/versions.py:3706-3709`). | Yes: `dev-build` (`cmru/src/cmru/versions.py:3706-3709`, `cmru/src/cmru/versions.py:1119-1128`). | Yes, exactly as `versions resolve`. | The same resolution refusals as `versions resolve`; this verb itself accepts the dev-build regime, but a later release refuses an internal OCI record in that regime (`cmru/src/cmru/versions.py:3560-3564`, `cmru/src/cmru/cli.py:8297-8327`). |
| `versions preview` | The committed `resolved` record is used for the reported comparison, while current candidates come from a fresh registry read (`cmru/src/cmru/versions.py:1587-1623`, `cmru/src/cmru/versions.py:3658-3679`). | No (`cmru/src/cmru/versions.py:3658-3705`). | No; preview is read-only (`cmru/docs/SPEC.md:108-112`, `cmru/src/cmru/versions.py:3658-3705`). | The same fresh-resolution shapes; a stale committed record reports `STALE` and exits 4 (`cmru/src/cmru/versions.py:3690-3704`, `cmru/docs/SPEC.md:114-120`). |
| `versions adopt` | It reads supported manifests to derive declarations, not a resolved version record (`cmru/src/cmru/versions.py:2336-2397`). | No (`cmru/docs/SPEC.md:2344-2347`). | No; it adds target declarations and does not write a `resolved` table (`cmru/src/cmru/versions.py:2398-2425`, `cmru/docs/SPEC.md:2344-2347`). | Discovery/config errors and a root target whose source identity disagrees with the manifest (`cmru/src/cmru/versions.py:2384-2396`, `cmru/src/cmru/versions.py:2413-2444`). |
| `publish` | No version record or regime; it publishes from a verified retained build or the caller's checkout (`cmru/src/cmru/cli.py:6324-6341`, `cmru/src/cmru/cli.py:6590-6641`). | No (`cmru/src/cmru/cli.py:6642-6650`). | No (`cmru/src/cmru/cli.py:6324-6341`). | Missing `--build-output`/`--from-checkout`, an invalid retained-build ID, multiple projects for a retained build, or a missing `push` step (`cmru/src/cmru/cli.py:6326-6341`, `cmru/src/cmru/cli.py:6597-6605`, `cmru/src/cmru/cli.py:9616-9629`). There is no dev-build refusal. |

The table deliberately has no `run` or `handler` row: `run` executes the selected declared project
steps, and `handler` dispatches a fixed library of project-step commands. Neither receives a
version-record selection or regime rule from CMru, so any access made by their commands belongs to
those commands rather than to the verb (`cmru/src/cmru/cli.py:2574-2652`,
`cmru/src/cmru/handlers.py:1229-1325`). The former `versions check` and `versions init` verbs are
absent from the shipped subcommand registry (`cmru/src/cmru/versions.py:3552-3594`).

The shipped behavior differs from two draft statements. The design's dirty-tree build row describes
intent, while the shipped build snapshots a commit and refuses selected-project uncommitted paths
unless allowed (`cmru/docs/DESIGN-build-release-regimes.md:18-20`,
`cmru/src/cmru/cli.py:6411-6453`). Its “stamped by the verb that invoked it” wording also describes
an older design: no build path invokes resolution; the shipped stamp is the explicit
`versions resolve --dev-build` flag (`cmru/docs/DESIGN-build-release-regimes.md:63-65`,
`cmru/src/cmru/versions.py:3560-3564`, `cmru/src/cmru/versions.py:3706-3709`).

## Invariant

S-CLI.6: the regime selects which record a command reads; it never decides whether a refresh
happens (`cmru/docs/SPEC.md:2409-2416`).

## `mode = "aligned"` versus the Playwright script

An aligned target first reduces each source to candidates satisfying the declared constraint and
age cutoff, intersects those pools by version, chooses the newest common version, and verifies that
the sources spell it consistently (`cmru/src/cmru/versions.py:1007-1014`,
`cmru/src/cmru/versions.py:1062-1095`). It refuses with exit 2 when the age-eligible pools share no
version; that answer covers both disjoint upstream sets and the case where a shared version is
present but too young (`cmru/src/cmru/versions.py:1063-1082`,
`cmru/src/cmru/versions.py:3631-3643`). The successful target result is then written with the normal
resolve machinery, including its `resolved` record and native outputs (`cmru/src/cmru/versions.py:1096-1104`,
`cmru/src/cmru/versions.py:3474-3537`).

`pwmcp/scripts/resolve-playwright-version.py` covers an overlapping but wider release-preparation
job. It intersects stable npm and PyPI version sets with the Microsoft Playwright image tag list,
applies the script's default two-day publication-age cutoff to npm and PyPI before that
intersection, and selects the highest remaining version (`pwmcp/scripts/resolve-playwright-version.py:2-10`,
`pwmcp/scripts/resolve-playwright-version.py:153-158`, `pwmcp/scripts/resolve-playwright-version.py:873-894`).
It then computes `r<N>` from `pwmcp-v<pw>-r*` tags and rewrites the PWMCP projections, including
`cmru.vars` (`pwmcp/scripts/resolve-playwright-version.py:11-23`,
`pwmcp/scripts/resolve-playwright-version.py:334-345`, `pwmcp/scripts/resolve-playwright-version.py:901-946`).
Those release-coordinate and downstream-projection effects are not part of the aligned branch: aligned
mode neither computes a counter nor writes `cmru.vars` (`cmru/src/cmru/versions.py:1062-1104`,
`cmru/src/cmru/versions.py:3397-3537`).

The counter calculation is consequently duplicated: the script scans
`pwmcp-v<pw>-r*` (`pwmcp/scripts/resolve-playwright-version.py:334-345`), and CMru's release
transaction scans the same tag shape (`cmru/src/cmru/version.py:411-425`,
`cmru/src/cmru/version.py:511-519`). That duplication is a known integration gap; it is not a defect
in `mode = "aligned"`. Declaring an aligned target can replace the upstream intersection selection
and produce a committed `cmru` record, but it does not replace the script's counter and consumer
projection work. The script should therefore not be retired merely because the declaration can
represent the intersection; retirement needs one owner for both the counter and the projected
release outputs.

## What this does not cover

N1's `[versions.outputs]` projection is a separate open item and is not defined here. This
reference also does not replace the regime design or the measured consumer survey; it only makes
the verb/read boundary and the aligned-target/script overlap explicit.
