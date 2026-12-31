# KI-249 — a moved VENDORED provider is a release signal

## Problem

`cmru release` decides inclusion only from commits touching the project's own
paths (`version.py::detect_changed_projects`). A project whose bundle fetches
another first-party project's wheel at BUILD time (wp-aio vendors the newest
`ciu` release; it has no exact pin) therefore stays "unchanged" when the
provider publishes a release, and the shipped bundle can never pick up the
provider's fix without an unrelated edit under the project's own directory.

`[[project.tool_dependencies]]` is not the right signal: it is a deliberate
exact pin (`version`, `sha256`), and its contract is "release even if the
provider moved". This design adds the distinct, unpinned-vendored fact.

## Declaration

A project opts in with an array on `[project]` in its `cmru.toml`:

```toml
[[project.vendored]]
project = "ciu"          # first-party provider whose releases are vendored
distribution = "ciu"     # wheel distribution name found in the bundle
```

`project` names a sibling CMRU project (its `prefix` locates the provider's
releases; like `tool_dependencies`, this is a local syntactic check -- the
cross-project lookup happens at probe time and an unknown provider is simply
unprobed). `distribution` is normalised across `-`/`_` and case to find the
provider's wheel in the bundle and in an older manifest's `files` map. A
project that declares nothing keeps byte-identical behaviour and manifests.
No CLI option or verb is added.

## Build-time record

The bundle build is the only place that knows which provider release it
actually fetched (`[vendor]` / `[stage]`). `cmru handler bundle-build` passes
the project's `vendored` declarations into `bundle.run_bundle` ->
`write_bundle_manifest`; after the final bundle tree exists, `bundle.py`
reads the staged `*.whl` filenames, finds the unique version for each declared
distribution (refusing a missing or ambiguous wheel), and writes it into the
bundle's `manifest.json` as a top-level map:

```json
"vendored": {"ciu": "7.30.0"}
```

The key is added only when at least one provider is declared, so existing
schema-1 manifests do not change. The record travels inside the published
bundle artifact; it survives the release transaction's candidate-unchanged
rule without mutating tracked source (which is why a project-root record
written after the tag was rejected).

## Plan-time probe

`version.py::detect_changed_projects`, only for a project with no commits under
its own paths since its last tag and with `vendored` declarations, compares the
recorded version with the provider's newest published release:

1. Resolve the provider's newest non-draft, non-prerelease release from the
   provider project's `prefix`, using `tool_deps.resolve_latest_release`
   (per-request timeout; the existing `tool_deps.urlopen` seam). The prefix is
   taken from full-estate orchestration facts retained on the consumer config,
   so a transaction-scoped release child that loads only the selected consumer
   still resolves a provider outside that selection.
2. Fetch the previous project release's bundle manifest from GitHub: the
   release-by-tag API gives its assets; the smallest/lexicographic
   `<tag>*<installer.asset_suffix>` bundle is downloaded and its
   `installer.manifest_name` member is parsed. The recorded version is
   `manifest["vendored"][provider]`; for an older manifest without that field
   it falls back to the `files` map's wheel filename for the declared
   distribution.
3. If recorded < newest (semver via `release._semver_key`), the project is
   INCLUDED with:

   `[INFO] Vendored provider moved: wp-aio (vendored ciu 7.29.0 -> 7.30.0 since wp-aio-v0.1.0)`

   and the ordinary "no commits under X/" skip line is not printed.
4. If recorded == newest (or recorded is newer), the probe prints nothing and
   the project keeps the exact unchanged/skip behaviour.
5. Any probe failure (no network, no previous release/asset/manifest, no
   provider config, malformed data) is advisory: the provider is skipped and
   the project falls back to its ordinary unchanged/skip decision. A release
   plan never fails and an offline `status` preview never crashes because the
   probe could not run.

The provider release check is deliberately "does the recorded version still
equal the provider's newest", not "compare against a floor" and not "latest is
greater than latest": a floor never moves on publish, and only the recorded
version says what the last bundle actually shipped.
