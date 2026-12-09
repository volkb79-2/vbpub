# Design — build and release regimes

Status: DRAFT (2026-12-09). Implements SPEC `S-VER.7`. Operator decisions recorded in
`.controller-state/cmru/STATE.md`; this note turns them into a change set.

## The problem this solves

The age window hedges against somebody else's release. Before this change the only lever for an
artifact we publish ourselves was a hand-written `age_window_days = 0` on the target. That was
applied at `nyxloom`'s `oci.mdt-base` and **omitted** at `nyxloom`'s and `topos`'s `oci.pwmcp`
(fixed in `737cd3384`), so a pwmcp we had just published stayed unusable for a full window.

A per-target age knob cannot express the real rule, because the right answer depends on **which
verb is running**, not on which image it is.

## The two regimes

| | `build` — regime `dev-build` | `release` — regime `released` |
|---|---|---|
| Source tree | anything, dirty included; contents taken as they are | branches off a commit, commits before building |
| Version of an internal target | a dev build; the latest local code | the released artifact it consumes |
| Version of an external target | latest local / unrestricted | resolved under the age window |
| Registry lookup for version selection | none for internal targets | required |
| History artifact | none | the commit it built from |
| A dev version may ship | n/a | **only behind the explicit override** |

## Why this is mostly classification, and where it is not

Measured against the shipped code (2026-12-09):

1. **Resolution already produces a dated snapshot.** `_native_output_files` writes
   `versions/oci-images-<date>.json` *and* `versions/oci-images.json`. A release pins to the commit
   it branched from, so the record it reads is the one committed with that commit. **Pinning needs
   no new machinery.**
2. **The record is already materialised into a committed artifact.** `[versions.outputs]` renders it
   through Jinja: `nyxloom`'s `oci.node-agent` becomes `infra/agent-cli/images.env` (tracked, with a
   dated sibling), consumed as `ARG NODE_IMAGE` by `infra/agent-cli/Dockerfile`. So `build` reads a
   **committed file**, which is exactly why a dirty tree works — the dirty tree's `images.env` is
   whatever it is.
3. `build` therefore already behaves as `dev-build`. `release` already pins. The one genuinely new
   control is **`release --resolve-versions`**.

`S-CLI.6` (no implicit resolution from build or release) is preserved: the regime selects which
record a command reads; it never decides whether a refresh happens.

## The change set

### 1. `--resolve-versions` (the only new CLI surface)

On `cmru release` only. Requests an explicit `versions resolve` inside the release transaction,
against the release's committed base, before the build steps. It is the deliberate answer to
"pick up the newer pwmcp" — otherwise you run `cmru versions resolve`, commit the record, then
release.

Refuses when combined with a dirty release source (the release transaction already refuses an
uncommitted scope path, so this falls out of the existing check).

Naming: `--resolve-versions`, not `--no-resolve`. There is no inverse flag; release never resolves
unless asked.

### 2. Regime recorded on the record

Each `resolved` block gains `resolved_regime` ∈ {`dev-build`, `released`}. Written by
`versions resolve` according to the verb that invoked it (`build` → `dev-build`; an explicit
`resolve` or `release --resolve-versions` → `released`).

Rationale: without it, "was this pin prod-vetted" is unanswerable from the file, and the
`NODE_DIGEST`-style deliberate omission shows the estate wants those judgements visible rather
than inferred.

### 3. The dev-version override

A record whose internal target carries `resolved_regime = "dev-build"` is releasable **only** with
an explicit override flag (`release --allow-dev-versions`), which prints every affected target and
its reason. The record itself is never mutated by the override: the exception is the human's, and
it is auditable by being explicit.

Without that flag, `release` refuses and names the targets and the remedy (`cmru versions resolve`
under the released regime, or `--resolve-versions`).

### 4. Internal-target identification

Needed only for the message quality of refusal #3 and for regime `dev-build`'s "no registry lookup
for internal targets". Do NOT infer "internal" from an image name — the estate already rejected
that heuristic (`DESIGN-GUIDE.md`: "CMRU never detects an origin"). The target declares it:

```toml
[versions.targets."oci.pwmcp".oci]
image = "ghcr.io/volkb79-2/pwmcp"
internal = true
```

Default `false`. With `internal = true`, `age_window_days` defaults to `0` unless the target
declares one explicitly, and that default is echoed into `resolved.age_window_days` so the record
stays self-describing.

This makes the 2026-12-09 fix (`age_window_days = 0` at both pwmcp consumers) the explicit
declaration of an already-decided fact rather than a per-consumer copy of a constant. Migration:
the two consumers migrate in the same change set; the `age_window_days = 0` line may remain as an
explicit override or be removed once `internal = true` supplies it.

## Invariants the change must preserve

- `S-CLI.6`: neither build nor release resolves implicitly. `--resolve-versions` is explicit
  request, not invocation.
- A full resolve writes exactly what it resolved; a narrowed `--target` resolve merges. (KI-236,
  fixed at `6c7afac0d`.)
- An own artifact must never be aged. (`test_versions_internal_targets.py`, `737cd3384`.)
- No credential is ever forwarded outside the configured registry origin.
- The record stays a plain, reviewable JSON document; no new file formats.

## Open, not blocking implementation

- Whether `--allow-dev-versions` belongs on `release` or on `publish` as well. Start with
  `release` only.
- Whether a `dev-build` record for an **external** target should also require the override. Proposed
  no: the age window already protects it, and the regime distinction matters for our own artifacts.
