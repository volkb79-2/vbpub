# tester-unified-go — the shared vbpub gating container for GO projects.
#
# Sibling of `tester-unified`, not a replacement for it. `tester-unified` is a
# Python 3.14 venv closure built from four projects' pyprojects; this is a Go
# toolchain. They are deliberately separate images:
#
#   > "Adding a Go toolchain to tester-unified would rebuild and re-risk the
#   > gate of ciu, cmru, topos and nyxloom to serve a project that still could
#   > not run its own e2e oracles there."
#   -- shared-ramdisk-depot-manager/gate/Dockerfile, which this file is
#      promoted from (its `unit` target, verbatim in substance).
#
# PROVENANCE: srdm built this first and proved it. Everything below was already
# working there; the only changes are de-srdm-ification (a generic run user) so
# a second Go project can use it without inheriting srdm's identity. srdm's
# `gate/Dockerfile` now layers its privileged systemd `e2e` stage ON TOP of
# this image rather than carrying its own copy of the toolchain setup.
# See assay/nyxloom-trove/decisions.md A-043.
#
# COCKPIT DOCTRINE, and the reason Go is NOT in the devcontainer: the gate is
# this image, never the devcontainer. The cockpit has no Go toolchain at all,
# so -- in srdm's own words -- "it cannot even pretend" to produce a ship
# signal. Adding one would manufacture exactly the pathway this doctrine
# exists to close, and would create a toolchain version that can drift from
# the one that ships. `tools/go` (a wrapper around this image) is how a
# cockpit gets Go ergonomics without a cockpit Go.
#
# Build through `build-image.sh`: it applies host cgroup placement and verifies
# both the released tester-base identity and the pinned Go toolchain identity.
#
# Run placement is NOT this file's business: every container must be placed on
# the host tier by its caller (srdm's tools/cgroup-parent.sh verifies the slice
# is real rather than trusting the name -- a typo'd slice fails OPEN).
#
# THIS IMAGE INHERITS ITS PYTHON INTERPRETER FROM tester-base AND NOTHING BELOW
# INSTALLS ONE (assay decision A-402, 2026-09-01). tester-base provides Python
# 3.14, with pip available but no project-specific Python closure. Assay is
# stdlib-only by design, its floor is `requires-python = ">=3.11"`, and its
# shipped ZIPAPP therefore runs in this image as-is. A Go project can judge its
# own coverage beside its own toolchain without this image growing a Python
# closure.
#
#   $ docker run --rm --network=none tester-unified-go:local python3 --version
#   Python 3.14.x
#
# Deliberately NOT an `apt-get install python3` layer: the interpreter comes
# from the first-party base, exactly as every Python consumer inherits it. The
# check that keeps this honest lives where it can fail:
# assay's `tests/qualification/test_go_r1_real.py` asserts `python3 --version`
# is at or above 3.11 INSIDE this image, so a base-image change that drops or
# downgrades the interpreter goes red instead of silently disarming every Go
# qualification (the outcome asserted, not the mechanism -- assay A-396).

# The upstream Go image is a released third-party artifact, not a vbpub base.
# Keep it in its own stage and copy only the toolchain into the released
# first-party tester-base below. `cmru.toml` records the same tag and digest.
ARG GO_TOOLCHAIN_IMAGE=golang:1.25@sha256:699337d620559a59b4a2bb298ad59611e535d2ee755a34cf2d2a98f37578dc80
# The final base must also be global: an ARG declared after the first FROM
# belongs to that stage and is not visible to a later FROM expression.
ARG TESTER_BASE_IMAGE=tester-base:local
FROM ${GO_TOOLCHAIN_IMAGE} AS go-toolchain

# Developer builds default to the local tester-base; `release_image.py build`
# passes the committed, released tag+digest record. There is no silent fallback.
FROM ${TESTER_BASE_IMAGE}

ARG GO_TOOLCHAIN_IMAGE
ARG TESTER_BASE_IMAGE

# OCI labels are inherited from tester-base. Reset its identity and record the
# two inputs that define this image's actual toolchain.
LABEL org.vbpub.tester-base.kind="" \
      org.vbpub.tester-base.source-hash="" \
      org.vbpub.tester-unified-go.base-image="${TESTER_BASE_IMAGE}" \
      org.vbpub.tester-unified-go.toolchain-image="${GO_TOOLCHAIN_IMAGE}" \
      org.opencontainers.image.title="tester-unified-go" \
      org.opencontainers.image.description="Go gate image on the released vbpub tester-base"

COPY --from=go-toolchain /usr/local/go /usr/local/go

# The gate runs as the uid that owns the host-side bind mount, so build
# artifacts and coverage files it writes are readable outside the container.
# A gate must give its run-uid a FULL identity: a passwd entry (os/user and
# anything calling getpwuid needs one), a group, a writable HOME, and XDG
# dirs. Without them suites fail with errors that look like breakage but are
# pure environment.
#
# 1003 is this estate's cockpit uid; override both ARGs on any host where the
# bind-mount owner differs. A wrong value fails loudly (permission denied on
# the mount), which is why it is a legitimate default rather than a hazard.
# The user NAME is fixed at `gate` rather than being an ARG: it is cosmetic
# (the uid/gid are what the bind mount cares about), and a name ARG would have
# to be re-expanded in the ENV block below, where a mismatch between the two
# would be silent.
ARG RUN_UID=1003
ARG RUN_GID=1003

RUN groupadd -g "${RUN_GID}" gate \
 && useradd -u "${RUN_UID}" -g "${RUN_GID}" -m -d /home/gate -s /bin/bash gate \
 && mkdir -p /home/gate/.config /home/gate/.cache /home/gate/.local/state \
 && chown -R "${RUN_UID}:${RUN_GID}" /home/gate

# Go's build and module caches must be writable by the run-uid, and they must
# NOT live on the bind-mounted worktree: a gate that writes cache into the
# repo pollutes the tree it is meant to be judging.
ENV HOME=/home/gate \
    XDG_CONFIG_HOME=/home/gate/.config \
    XDG_CACHE_HOME=/home/gate/.cache \
    XDG_STATE_HOME=/home/gate/.local/state \
    PATH=/usr/local/go/bin:/go/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    GOPATH=/go \
    GOCACHE=/gocache \
    GOMODCACHE=/gomodcache \
    GOFLAGS=-mod=mod \
    GOTOOLCHAIN=local

# Prewarm the standard library into the shared cache so a gate run compiles
# only the project under test. Built as the run-uid so the cache is owned by
# whoever will use it -- a root-owned cache is silently unusable and every run
# pays full rebuild cost while looking fine.
RUN mkdir -p "${GOPATH}" "${GOPATH}/bin" "${GOCACHE}" "${GOMODCACHE}" \
 && chown -R "${RUN_UID}:${RUN_GID}" "${GOPATH}" "${GOCACHE}" "${GOMODCACHE}"
USER ${RUN_UID}:${RUN_GID}
RUN go build std

WORKDIR /src
