"""The agent-cli image base is a RESOLVED version, never a constant in a Dockerfile.

Three separate failures produced this module, all measured before it was written
(P2, nyxloom-versions, 2026-12-05):

1. `oci.node-agent` was a ROLLING target on the literal tag `26-slim`. Docker Hub
   moves that tag on every push, so `cmru versions resolve` refused it as
   younger than the 14-day window (the original operator field failure). It is
   now a SemVer target on `{version}-slim`, so the chosen tag is a released
   `node:26.<minor>.<patch>-slim`.

2. The obvious SemVer spelling `>=26,<27` does NOT bind the major. cmru's SemVer
   subset orders a prerelease BELOW its release (`_semver_key` gives a
   prerelease `stable = 0` and a bare `27` the key `(27, 0, 0, 1, ())`), so
   `>=26,<27` accepts `27.0.0-alpha.0.1.0-trixie` -- the tag cmru actually
   selected when the window was measured. `<27.0.0-0` is the spelling that
   excludes prereleases of 27 and still admits every 26.x release.

3. `oci.mdt-base` is OUR OWN ghcr image, so the 14-day external-vetting window
   does not apply to it; it opts out with `age_window_days = 0` at TARGET level.

The tests below pin the BEHAVIOUR (which versions the declared constraint
accepts) rather than the prose, and they keep the trap from reappearing in any
OCI target of this project or of `tls-edge` (where `>=3.7.0,<3.8.0` selected
traefik's WINDOWS variant tag `v3.8.0-windowsservercore-ltsc2025`).
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

NYXLOOM = Path(__file__).resolve().parents[1]
REPO = NYXLOOM.parent
DOCKERFILE = NYXLOOM / "infra" / "agent-cli" / "Dockerfile"
IMAGES_ENV = NYXLOOM / "infra" / "agent-cli" / "images.env"


def _target(project: str, target_id: str) -> dict:
    """The declared target table, `resolved` state and all (assertions read keys only)."""
    document = tomllib.loads((REPO / project / "cmru.toml").read_text(encoding="utf-8"))
    target = document["versions"]["targets"][target_id]
    assert isinstance(target, dict), target_id
    return target


def _semver():
    return pytest.importorskip(
        "cmru.version_registry",
        reason="the resolver module supplies the SemVer subset these pins are read with",
    )


# --- one target: the node base is a released minor -----------------------------------------

def test_node_agent_is_a_semver_target_with_no_bare_upper_bound():
    """D1: `{version}-slim` + `>=26.0.0,<27.0.0-0`, and `selection` left at its default."""
    target = _target("nyxloom", "oci.node-agent")
    assert target["constraint"] == ">=26.0.0,<27.0.0-0"
    assert target["oci"]["tag"] == "{version}-slim"
    # `semver` is the documented default; writing it would make a rolling target
    # look one edit away, so it is DELETED rather than restated.
    assert "selection" not in target["oci"]


def test_the_node_constraint_refuses_the_next_major_prerelease():
    """The behaviour the spelling exists for, read through cmru's own subset."""
    semver = _semver()
    constraint = _target("nyxloom", "oci.node-agent")["constraint"]
    # The prerelease cmru selected under the naive `>=26,<27` spelling.
    assert semver.version_satisfies("27.0.0-alpha.0.1.0-trixie", constraint) is False
    # A real released minor of the pinned major is still admitted.
    assert semver.version_satisfies("26.13.0", constraint) is True
    # And the trap itself, so a future "simplify the constraint" edit meets it here.
    assert semver.version_satisfies("27.0.0-0", ">=26,<27") is True


# --- one target: our own image is not age-windowed -------------------------------------------

def test_mdt_base_opts_out_of_the_age_window_at_target_level():
    """D2: `age_window_days = 0` is a TARGET sibling; under `.oci` the config is refused (exit 2)."""
    target = _target("nyxloom", "oci.mdt-base")
    assert target["age_window_days"] == 0
    assert isinstance(target["age_window_days"], int) and not isinstance(target["age_window_days"], bool)
    assert "age_window_days" not in target["oci"]
