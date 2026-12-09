# Survey — which regime every consumer needs (U4)

Status: RECORDED (2026-12-09). Companion to `DESIGN-build-release-regimes.md` and SPEC `S-VER.7`.
The design note says *what* the regimes are. This survey says *which of the estate's 20 cmru
consumers* is in which regime, and where the declaration is missing.

Measured against the checked-in `cmru.toml` files on 2026-12-09, not against prose.

## The axes

A consumer's regime is not one fact; it is three questions asked of one `cmru.toml`. Every
consumer answers all three, and the answers are what a release has to get right.

| Axis | Question | Consequence if wrong |
|---|---|---|
| **A — own artifact** | Does any target point at an image this estate publishes (`ghcr.io/volkb79-2/…`)? | An own artifact aged by an external rule: a fresh release stays unusable for a window (the 2026-12-09 pwmcp defect). |
| **B — producer** | Does the project run `cmru release` (i.e. it is a *source* of versions, not only a consumer)? | A producer whose own release re-resolves its inputs at build time ships a different artifact than the one it certified. |
| **C — regime at each verb** | Which record does `build` read versus `release`? | A dev-build pin released as if vetted (the reason for `resolved_regime` + `--allow-dev-versions`). |

Axis C is the one the regime model *adds*. Axes A and B already exist as facts on disk; the survey
records who has them, because the model's default (`internal = false`, regime stamped by verb) is
only correct if the declarations match the facts.

## The measured estate

20 projects carry a `cmru.toml`; **158 version targets in total** — 80 across the 18 `vbpub`
projects plus `dstdns`'s 74 and `netcup-api-filter`'s 4. Own-image targets are the only
place A is non-zero.

| Project | Targets | Own (A) | Producer (B) | Global age window | Note |
|---|---:|---:|---|---:|---|
| vbpub/nyxloom | 10 | **2** | yes | 14 d (per target) | `oci.mdt-base` + `oci.pwmcp` are ours; `oci.pwmcp` was the defect |
| vbpub/topos | 4 | **1** | yes | — | `oci.pwmcp` ours; also the defect |
| vbpub/mdt-cockpit | 51 | 0 | yes | — | largest consumer, no own image |
| vbpub/pwmcp | 2 | 0 | yes | 14 d | publishes `ghcr.io/volkb79-2/pwmcp` but declares no target for it |
| vbpub/dstdns | **74** | 0 | yes | 14 d | in `/workspaces/dstdns`; live gate calls `cmru versions check` (KI-237) |
| netcup-api-filter | 4 | 0 | yes | **7 d** | the only consumer with a non-14 d window; live gate calls `cmru versions check` (KI-237) |
| vbpub/cgprofile, ciu, cmru, tester-base, tls-edge, vm-lab | 1–6 each | 0 | yes | mixed | ordinary external-only consumers |
| vbpub/agctl, assay, augeaswrap, fleetd, hostobs, iogovmon, run-gate-project, mdt-vsc-companion | 0 | 0 | yes | — | `cmru.toml` present but no version targets; still declares `[project.release]` |

**The producers.** Every one of the 20 projects declares `[project.release]`, so every one of them
is a *source* of versions. Axis B is therefore universal, not a subset: the regime model's
`release` path applies to all 20, and "a producer whose own release re-resolves its inputs at build
time" describes every project here — not an edge case.

That materially raises the stakes on C3/C4. `release` today pins because it reads the committed
record (design note point 1), but nothing *enforces* that a build step does not re-resolve. After
U1, `resolved_regime` makes it visible: a project that resolves on a dirty tree and then runs
`release` will carry `dev-build` records, and C4 refuses them. All 20 projects have this exposure
equally, so the migration is estate-wide rather than targeted.

## What each regime answer implies

1. **Axis A is under-declared.** Three targets point at our own registry, and all three carry a
   hand-written `age_window_days = 0` (added 2026-12-09 at `737cd3384`). After U1, the correct
   declaration is `internal = true` on the `.oci` table, and the window defaults from it. The
   survey's job is the *check*: `test_versions_internal_targets.py` must keep naming the three,
   and must keep passing after the migration.
2. **Axis B is universal, so a declaration already exists.** Every project declares
   `[project.release]`; that *is* the producer declaration, it just was never read as one. The
   regime model needs no new knob for B — it derives "this is a release" from the verb, and the
   declaration is already in the file. The survey records that the 20 declarations exist so a
   later change does not treat "is a producer" as something that needs guessing.
3. **Axis C is a declaration the records already carry.** `resolved_regime` is written by the verb;
   no `cmru.toml` declares it. The survey's contribution is a per-consumer expectation: a consumer
   whose `build` runs on a dirty tree (all of them) must never see a `dev-build` record reach a
   `release`. That is C4's refusal, and it is the same for all 20.

## Where the defect is (and the live one U3 exposes)

- **Fixed, pending merge:** `nyxloom` `oci.pwmcp` and `topos` `oci.pwmcp` had no
  `age_window_days = 0` and inherited the 14-day window, so a pwmcp we published on 2026-12-04
  stayed unusable until 2026-12-18. Commit `737cd3384` + the guard test.
- **OPEN, confirmed on the U1 branch — two live gates call a verb that no longer exists.**
  `dstdns/cmru.toml:144` and `netcup-api-filter/cmru.toml:63` both execute
  `argv = ["cmru", "versions", "check", …]` from their own release gate. The U1 branch's CLI
  surface carries only `versions/adopt`, `versions/preview` and `versions/resolve` —
  **`versions check` and `versions init` are gone**, so both projects' gates fail at that command
  the moment the new cmru reaches them. The replacement is `cmru versions preview <project>`.
  **Both are other repos' files** — no code change here; the upgrade note for the major release
  must name `dstdns/cmru.toml:144` and `netcup-api-filter/cmru.toml:63` and the operator migrates
  them with the release. Filed as KI-237, with the corrected line numbers measured on 2026-12-09.

## Open questions this survey surfaces

1. **Does `pwmcp` need to declare itself internal?** It *publishes* `ghcr.io/volkb79-2/pwmcp` but
   its own `cmru.toml` has no target for it. The consumers that use it (`nyxloom`, `topos`) do
   declare it. The survey says: no declaration needed on pwmcp itself — it is a producer, and the
   regime model asks only consumers. Confirm at implementation.
2. **Should axis B become a declaration?** A `[project] producer = true` would let a release know
   it is certifying its own inputs. Proposed no: the regime model derives it from the verb, and a
   declaration that duplicates what the command already knows is the hazard this estate keeps
   legislating against.
3. **The 7-day window at `netcup-api-filter`** is a deliberate operator choice (bundle cadence), and
   must survive the regime migration unchanged. Recorded here so a later "normalize the window"
   change does not silently flatten it.

## Not covered

`debian-install-v2` has no `cmru.toml` adoption yet (it needs the `get.py` installer first) and
therefore is not a consumer. `dstdns`'s own 74-target file is surveyed above, but its release
pipeline is the dstdns controller's, not this session's, so only its target inventory is recorded.
