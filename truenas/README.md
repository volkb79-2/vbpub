# TrueNAS

This directory is the umbrella for TrueNAS-specific work:

- [`tnt/`](tnt/README.md) is the released TrueNAS TUI and CLI product.
- [`unchained/`](unchained/README.md) contains the TrueNAS storage, boot-pool
  patch, golden-image, vanilla-ISO and VM-tooling subprojects.
- `docs/` holds the programme documents:
  [GOAL](docs/GOAL-2026-12-13.md) and
  [consolidation plan](docs/PLAN-truenas-consolidation-20261213.md).

`unchained` owns the boot-pool-patch, golden-image and TCG VM state in
`truenas/unchained/vm-lab/`; consumers ask the resolver with project
`truenas/unchained`. `tnt` currently retains its own live-acceptance VM state
under `truenas/tnt/vm-lab/`; P2 consolidates that under `unchained` and removes
the tnt placeholder. A consumer may use another project's VM by explicit path
but must not keep a copy.

Each subproject has its own registered gates:

- `unchained/run-gate.toml` declares 21 lanes, including `unit` and
  `unit-boot-pool-patch`.
- `tnt/run-gate.toml` declares `r0-r1`, `ux-focused`, the opt-in `r2` mutation
  lane, and the operator-run `live-v27` and `live-update` lanes.

Use each subproject's README and consumer guide for commands. This page only
records the directory boundary and ownership.
