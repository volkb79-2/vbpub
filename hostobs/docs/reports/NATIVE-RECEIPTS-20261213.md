# Native receipts, 2026-12-13 — HOB-134 closed, HOB-135's live half met, HOB-139 found

Unprivileged uid 1003 (`runner`), the probe run on the host kernel (**not** in a container and not
in a guest) on **v1001** and **r1002**, both Debian 13, kernel `7.3.4+deb13-amd64`, systemd
257.13. The point of running both is that a difference in an answer is then a difference in a
*host*, never in a build: the probe is byte-identical on both,
sha256 `bdd5f5b6281d22b06a00371ea05462988d5629da8b29a26af692d569e02b4a3b`, built from local
`main` `d63912244` with `tools/cargo-offline.sh build --release --locked --offline` in
`tester-unified-rust:rs-20261124b` (exit 0 on each host).

The full transcripts are session evidence
(`.controller-state/sessions/vbpub-hostobs-20261128T213401Z-3581770/evidence/hob134-native-20261213/`,
gitignored, with a report and the scripts that produced them). This file is the durable excerpt a
reader of the repository can check facts against; the sha256s bind each claim to bytes.

| transcript | host | bytes | sha256 |
|---|---|---|---|
| `transcript-v1001.txt` | v1001 | 2,526 | `227bd80e13109049ad5d4f121370b536e5250b89c3e57703b09f8b3134d3211d` |
| `transcript-r1002.txt` | r1002 | 2,568 | `a006df99b0a020b76f80e212b59bf39420b46d9f2e1e6ce3b180ffe7627048fa` |
| `transcript-hob135-v1001.txt` | v1001 | 8,724 | `53453d549e4c3b583a7d489eb41fc373efdef09da8ecc261d13116cf6889a4f1` |
| `transcript-hob135-r1002.txt` | r1002 | 8,679 | `1b6422e64ac158e2d82bbad5365c8e0f3017ac3908c7ef235c271e9ff413de51` |

## HOB-134 — a name no fragment defines

`hob134-ghost-<pid>.slice`, asked for the first time and again one tick later, with systemd's own
answer beside each call. Identical on both hosts apart from the pid suffix:

```
systemctl show … -p LoadState,ActiveState,FragmentPath,ControlGroup
   LoadState=loaded  ActiveState=inactive  FragmentPath=  ControlGroup=
answer 1   facts-cold          → unit-unresolvable: systemd does not resolve the named unit
answer 2   unit-unresolvable: systemd does not resolve the named unit
```

`no-such-unit.slice` answers the same, where the pre-fix binary answered `unit-not-loaded`.
Authored inactive services stay `unit-not-running` (`nftables.service`, `debug-shell.service`), and
`chrony.service` (`LoadState=not-found`) stays `unit-unresolvable`. HOB-134's exit criterion 2 is
met on both hosts.

## HOB-135 — the advertised verbs and the two refusals

```
hello @ observer    verbs = ["hello", "annotate", "resource-limits"]   proto 1.2
snapshot_at @ observe    unknown-verb — the verb is not served
snapshot_at @ observer   forbidden    — the verb is not available at this level
status @ observe         tiers = []
```

The advertised list is derived from one `serves(verb, level, caps)` decision, and the two refusals
are the two different questions a client must be able to tell apart: "this build cannot serve it"
(permanent) versus "not at this level" (a level refusal). Both hosts agree.

## HOB-139 — a *running* synthesised slice, found by this receipt

```
system.slice   loaded, active, FragmentPath=, ControlGroup=/system.slice, 119 children (v1001)
               → unit-unresolvable — "systemd does not resolve the named unit"      (both hosts)
init.scope     loaded, active, FragmentPath=, ControlGroup=/init.scope
               → unit-unresolvable                                                 (both hosts)
user.slice     loaded, active, FragmentPath=/usr/lib/systemd/system/user.slice
               → facts, state "value"                                              (both hosts)
```

The sentence is false for `system.slice` and `init.scope`: systemd resolved them and reported their
cgroups. The rule that closed HOB-134's *inactive* case over-extends to the active one; filed as
HOB-139 with the split (empty fragment and not running ⇒ `unit-unresolvable`; empty fragment and
running ⇒ `unit-not-loaded`).

## How to reproduce (the four traps, each cost a launch)

1. `LISTEN_FDNAMES` is required and **not inherited**: pass `--fdname=observe:operator:observer` to
   `systemd-socket-activate`. An exported variable reaches the activator, not the exec'd child.
2. The activator execs the probe on the **first** connection and that connection is lost — retry once.
3. The first answer is `facts-cold` until the acquisition worker's first refresh completes, and a
   quick retry can be `facts-stale`; a receipt must retry and print every attempt, so the window is
   visible instead of hidden.
4. A probe config from before P-2 is refused (`missing field facts_max_age_ms`): the three `facts_*`
   keys are required.
