# Upgrading to cmru 8.0 (from 7.x)

8.0.0 is a MAJOR release because it **removes two `versions` verbs**. SPEC section 2's
breaking-change policy requires a major bump for a removed command, hence 8.0.0.

## The breaking change: `versions check` and `versions init` are gone

The `versions` verb family was renamed. On 7.5.0:

| 7.5.x verb | 8.0.0 replacement |
|---|---|
| `cmru versions check [PROJECT]` | **`cmru versions preview [PROJECT]`** |
| `cmru versions init` | removed — declarations are authored by hand or by `versions adopt` |

`cmru versions adopt`, `versions resolve` and the new `versions preview` remain.

**Two live release gates call the removed verb and WILL fail on their next run.**
Both are outside this repository and must be migrated by their owners:

| file | line | current argv | change to |
|---|---|---:|---|
| `dstdns/cmru.toml` | 144 | `["cmru","versions","check","dstdns"]` | `["cmru","versions","preview","dstdns"]` |
| `netcup-api-filter/cmru.toml` | 63 | `["cmru","versions","check","naf"]` | `["cmru","versions","preview","naf"]` |

There is no compatibility alias: a missing verb is a usage error, not a deprecation warning.
Migrate both before the new `cmru` reaches those gates. Filed as KI-237.

## The regime model: build and release differ

`build` takes whatever the tree contains; `release` consumes the RELEASED artifact of every
internal target. A resolution now records which regime produced it:

- `versions resolve` records `resolved_regime = "released"` (the default, unchanged meaning).
- `versions resolve --dev-build` records `resolved_regime = "dev-build"`.
- A record with **no** `resolved_regime` is a legacy record. It stays absent when loaded and is
  **not** treated as `released` — no regime has been established for it.

**`cmru release` refuses an internal target whose committed record says `dev-build`,** naming every
such target. `release --allow-dev-versions` accepts them and prints each exception and its reason;
it does not rewrite the record.

**Nothing is auto-migrated.** Regenerate committed records with `versions resolve` (or
`release --resolve-versions`, below) to establish a regime. A release that hits a legacy
un-registered internal target behaves as it did on 7.x until that target is resolved once.

## `release --resolve-versions`: deliberate refresh

`release` **pins to the committed record**. It does not silently re-resolve, so two releases of one
commit cannot consume different internal builds.

To deliberately refresh, run `cmru release --resolve-versions`. It refreshes the committed records
from the candidate, then releases from them, and **refuses** a dirty candidate, a dirty or
untracked config, or `--resume`. **There is no `--no-resolve`.** The old escape hatch is withdrawn
on purpose: an opt-out that silently skipped a refresh let a stale record ship without anyone
noting a decision.

## `internal = true` replaces hand-written `age_window_days = 0`

An estate-owned image (`ghcr.io/volkb79-2/…`) declares its zero-day age window on the source:

```toml
[versions.targets."oci.pwmcp".oci]
image = "ghcr.io/volkb79-2/pwmcp"
tag = "v{version}"
internal = true          # replaces age_window_days = 0
```

An internal target with no explicit window defaults to `0`; an explicit per-target
`age_window_days` still wins. A `cmru.toml` that keeps a hand-written `age_window_days = 0` keeps
working unchanged — but the declaration is now redundant, and the estate test
`test_versions_internal_targets.py` requires every estate-owned image to carry `internal = true`.

## New exit-2 refusals: an internal fact must agree with its declaration

A committed record's `resolved.internal` must now equal the target's own `.oci.internal`. Either
direction of disagreement is a configuration error (exit 2) naming both sides:

- a record claiming `internal = true` under a target that does not declare it, and
- a record claiming `internal = false` under a target that does.

A record **without** the `internal` key is legal and means "external" — the silent default. This
catches a hand-edited record that would otherwise certify a false internal fact and skip the age
window. The refusal message, when no `.oci` table exists at all, says so rather than claiming
`.oci.internal = false`.

## Unsupported: mixing 7.x and 8.0.0

A released 7.x `cmru` does not know `resolved_regime` or `.oci.internal`, and rejects them as
unknown keys. An 8.0.0 process writes both. Upgrade every machine that runs `cmru` against the
estate; do not run a 7.x controller beside an 8.0.0 one on the same `cmru.toml` files.
