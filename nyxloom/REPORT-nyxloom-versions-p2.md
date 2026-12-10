# nyxloom versions P2 — report

Intent: the agent-cli image base stops being a hand-typed rolling tag and becomes a
resolved version, recorded and testable; the same prerelease trap is closed in every OCI
target of the estate that `{version}` templates can reach.

| # | subtask | outcome |
|---|---|---|
| 1 | decide the target shape (`oci.node-agent`) | `{version}-slim`, SemVer, `>=26.0.0,<27.0.0-0` — `<27` admits `27.0.0-alpha…` (`0ce8d56b2`) |
| 2 | `oci.mdt-base` age window | `age_window_days = 0` at TARGET level; under `.oci` cmru exits 2 (`208cd12f3`) |
| 3 | the versions record | `cmru versions resolve nyxloom` run and committed (`67b20ba3a`) |
| 4 | the artifact chain | Dockerfile takes `ARG NODE_IMAGE`; `images.env` + `images-20261205.env` + `versions/oci-images*.json` are three views of one resolve (`a47c1ac22`, `b4bbb6949`) |
| 5 | the estate's other OCI targets | `tls-edge` traefik `>=3.7.0,<3.8.0-0`, `pwmcp` playwright `<2.0.0-0`; `nyxloom`/`topos` `oci.pwmcp` left alone by named exemption |
| 6 | docs | `cmru/docs/CONSUMERS.md` “An upper bound admits prereleases…”, `cmru/docs/SPEC.md` constraint paragraph |
| 7 | gate + self-review | two gate reds found and fixed; self-review found three more defects (see below) |

## The resolve (measured, `cd nyxloom && PYTHONPATH=$PWD/cmru/src GH_TOKEN=$(gh auth token) python -c "…cmru versions resolve nyxloom"`)

```
nyxloom  oci.node-agent   26.13.0   26.13.0   matches  14d  oci-image-created-fallback
nyxloom  oci.mdt-base   trixie-py3.14-php8.5-latest … matches  0d
```

Committed record: `image=docker.io/library/node`, `tag=26.13.0-slim`, `version=26.13.0`, no
digest (cmru records a digest for ROLLING targets only). `images.env` and
`images-20261205.env` are byte-identical; `f"{image}:{tag}"` equals the rendered
`NODE_IMAGE`.

## traefik, before and after (re-measured against the real tag list)

`library/traefik`, 2806 raw tags (`tags/list` is unmetered):

- `>=3.7.0,<3.8.0` → **120** matches, top match `v3.8.0-windowsservercore-ltsc2025` — a
  WINDOWS image, deployed as if it were a Linux proxy.
- `>=3.7.0,<3.8.0-0` → **97** matches, top `v3.7.20`.

## Gate

`nyxloom:tester-unified` via `scripts/controller/remote-gate.sh r1002`. The code head is
`26440fc10a759f664aaf403fa9971a2aa9375de3`:

- run `rgw-tester-unified-20261205T043536-r1002`, verdict **PASS**, exit 0,
  `run-gate.commit=26440fc10a759f664aaf403fa9971a2aa9375de3`
  (checkout verified on host).
- R0 PASS, R1 PASS, changed-line coverage `0/0 = 100%`, base `83a7c474b` (merge-base of
  `main`).
- `env_effective PYTHONPATH = src:../cmru/src` — the fix below is what the lane ran with.

Two earlier runs on this branch, both worth recording because each found a real defect:
`…034037-r1002` FAIL (the red this report's first section is about) and
`…041917-r1002` PASS on `5e7725a9a`.

## What the gate found, and what it cost

**Red 1 — the lane judged the image's cmru, not the checkout's.** `tests/test_versions_image_pins.py:217`
raised `AttributeError: module 'cmru.version_registry' has no attribute '_oci_tag_matcher'`.
The matcher landed in `bb38ecaeb` (KI-123, 2026-12-04); the lane image `tester-unified:local`
was built 2026-11-27 and installs cmru from source at build time, so it carries **7.5.0**,
which has `version_satisfies` and `_semver_key` but not the matcher. `PYTHONPATH = "src"`
alone therefore resolved cmru from the wheel. Fixed by `src:../cmru/src` (precedent:
`ciu/assay.toml:52`, same reason), and the CX-D1 guard in
`tests/test_packaging_cli_extended.py` now admits exactly `{"src", "src:../cmru/src"}` and
also pins ORDER, so `src` cannot be dropped behind a sibling that shadows it. CX-D1's actual
rule — cli_extended is never a source root — is untouched.

**Red 2 — a masked assertion with the direction backwards.** Fixing red 1 exposed it:
`:222` asserted `version_satisfies("1.62.0-alpha", ">=1.62.0,<2.0.0") is True`. It is
**False** on 7.5.0 *and* on the tree: a prerelease sorts BELOW its release, so only an UPPER
bound can exclude it, and `>=1.62.0` already excludes `1.62.0-alpha`. The test now states the
true half through the resolver's own matcher: `v{version}-noble` ADMITS `v2.0.0-alpha-noble`
under `<2.0.0` and refuses it under `<2.0.0-0`. Its docstring claimed “a bare `<` is still
safe”; corrected to “safe against VARIANT tags, not against prereleases”.

This is the general hazard the estate names: the AttributeError made every later line of that
test unreachable, so an assertion that had never passed was invisible until the first line
was repaired.

## Self-review findings (all fixed, in `37c8bf7a9`)

1. **The publish path never received `NODE_IMAGE`** — a default is a hazard when it
   substitutes for a fact: `a47c1ac22` made the Dockerfile's base a DEFAULTLESS
   `ARG NODE_IMAGE`, but the only build that ships is `build-push.py` →
   `docker buildx bake all` (`docker-bake.hcl`; driven locally by ciu, for release by
   cmru's oci-image-release step). Its `nyxloom-agent-cli` target forwarded every other ARG
   and not this one, so `FROM ${NODE_IMAGE}` would fail there while the README's manual
   `docker build` worked — the base chosen by the record on no build at all. Fixed at both
   ends: `build-push.py` reads `images.env` and exports `NODE_IMAGE` into the bake
   environment; the bake file declares `variable "NODE_IMAGE" {}` with **no default** and
   forwards it. `agent_cli_node_image()` exits 1 on a missing/empty/comment-only record and
   names the resolve command, instead of passing an empty arg that fails one layer later
   with a message about the Dockerfile.
2. **`tls-edge/cmru.toml` carried `P2-F1`**, an identifier defined nowhere in the repo;
   replaced with the measurement it stood for.
3. **The README documented only the manual build** — an adopter would never find the path
   that publishes. It now names `build-push.py`, the bake file's defaultless variable, and
   why.

Two witnesses were added so the fixes cannot silently revert: one asserts the bake target
forwards `NODE_IMAGE`, has no default, and that `build-push.py` exports it; the other asserts
the value equals `images.env` and that an absent record exits 1.

**Consciously left:** `images.env` has no trailing newline (cosmetic, and the file is
machine-generated); `NODE_DIGEST` is emitted only under an `{%- if node.digest %}` branch
that is unreachable while `oci.node-agent` is SemVer — its own comment says why, and a
`NODE_DIGEST=` line in a build-args file would be a silent wrong value.

**One anomaly worth recording.** The edited test file at `:215-232` was rewritten
out-of-process twice (`1962cd4f6`, `26440fc10`, from a concurrent agent on this same branch),
replacing the resolver's `_oci_tag_matcher` calls with a hand-rolled `_template_capture`
helper. The original content was restored before my commit; the concurrent commits are
gated above and PASS. The concern is design, not correctness of that head: a test that
re-implements the library's template grammar can agree with it while disagreeing with the
resolver, which is the one thing these pins exist to prevent. Raised for the independent
review rather than reverted, because the branch is shared.

## Not done, deliberately

- **pwmcp/topos `constraints/`** (uv-generated PyPI pins from the same resolve) were
  generated during the resolve and **not committed**: that is a separate tool's output and
  this package's scope is the OCI base.
- **The cmru product change** for a global prerelease-excluding default is not made; this
  package spells `<X.0.0-0` in each file and documents it.
- **Docker Hub rate limits** — a resolve costs ~8 manifest GETs and shares the per-IP quota
  across lanes. Re-run with the meter checked; `~/.cache/cmru/versions-resume-<sha256>.json`
  holds resume state.
- `cmru/docs/CONSUMERS.md:904`'s example is a bare fence (the doc-example test counts only
  ` ```toml ` blocks: 6, unchanged); it parses as TOML if ever re-tagged.

## HAND-BACK

Code head **`26440fc10a759f664aaf403fa9971a2aa9375de3`**, gated PASS by
`rgw-tester-unified-20261205T043536-r1002` (R0 PASS, R1 PASS, changed-line `0/0`, bound
commit verified on host).

Proof that nothing after it matters:

```
$ git diff --name-only 26440fc10a759f664aaf403fa9971a2aa9375de3..HEAD \
    -- nyxloom/src cmru/lib nyxloom/tests cmru/src
DIFFPROOF_START
DIFFPROOF_END
```

empty output. The only commits after the code head touch `cmru/docs/`.
