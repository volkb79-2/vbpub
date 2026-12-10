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

import json
import re
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

NYXLOOM = Path(__file__).resolve().parents[1]
REPO = NYXLOOM.parent
DOCKERFILE = NYXLOOM / "infra" / "agent-cli" / "Dockerfile"
NYXLOOMD_DOCKERFILE = NYXLOOM / "nyxloomd" / "Dockerfile"
IMAGES_ENV = NYXLOOM / "infra" / "agent-cli" / "images.env"
BAKE_FILE = NYXLOOM / "docker-bake.hcl"
BUILD_PUSH = NYXLOOM / "build-push.py"


def _target(project: str, target_id: str) -> dict:
    """The declared target table, `resolved` state and all (assertions read keys only)."""
    document = tomllib.loads((REPO / project / "cmru.toml").read_text(encoding="utf-8"))
    target = document["versions"]["targets"][target_id]
    assert isinstance(target, dict), target_id
    return target


def _record(project: str) -> dict:
    path = REPO / project / "versions" / "oci-images.json"
    assert path.is_file(), f"{path} is missing: run `cmru versions resolve {project}` and commit versions/"
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["generated_by"] == "cmru versions resolve"
    return record


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _age_window_days(target: dict) -> int:
    project = tomllib.loads((NYXLOOM / "cmru.toml").read_text(encoding="utf-8"))
    root = tomllib.loads((REPO / "cmru.orchestration.toml").read_text(encoding="utf-8"))
    return int(
        target.get(
            "age_window_days",
            project.get("versions", {}).get("age_window_days", root["versions"]["age_window_days"]),
        )
    )


def _assert_mdt_base_pin(dockerfile: str, target: dict, entry: dict) -> None:
    defaults = re.findall(r"^ARG NYXLOOM_BASE=(\S+)$", dockerfile, re.MULTILINE)
    assert len(defaults) == 1
    assert re.search(r"^FROM \$\{NYXLOOM_BASE\}$", dockerfile, re.MULTILINE)
    assert target["age_window_days"] == target["resolved"]["age_window_days"] == 0
    assert "age_window_days" not in target["oci"]
    assert target["oci"]["image"] == entry["image"]
    assert target["resolved"]["sources"]["oci"]["digest"] == entry["digest"]
    assert defaults[0] == f"{entry['image']}:{entry['tag']}@{entry['digest']}"


def _assert_wheelbuild_python_pin(dockerfile: str, entry: dict, oci: dict) -> None:
    assert oci["image"] == entry["image"] == "mirror.gcr.io/library/python"
    release_args = re.findall(r"^ARG PYTHON_RELEASE=(\S+)$", dockerfile, re.MULTILINE)
    digest_args = re.findall(r"^ARG PYTHON_IMAGE_DIGEST=(sha256:[0-9a-f]{64})$", dockerfile, re.MULTILINE)
    from_lines = re.findall(r"^FROM\s+(.+)$", dockerfile, re.MULTILINE)
    expected = "mirror.gcr.io/library/python:${PYTHON_RELEASE}-slim@${PYTHON_IMAGE_DIGEST} AS wheelbuild"
    assert len(release_args) == len(digest_args) == 1
    assert from_lines.count(expected) == 1, "wheelbuild FROM must use its recorded image, tag, and digest args"
    assert f"{release_args[0]}-slim" == entry["tag"] == oci["tag"]
    assert digest_args[0] == entry["digest"]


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


def test_nyxloomd_base_uses_the_mdt_base_record_digest():
    """The owned GHCR base is adopted at release with a recorded digest and a zero-day window."""
    target = _target("nyxloom", "oci.mdt-base")
    record = _record("nyxloom")
    entry = record["targets"]["oci.mdt-base"]
    dockerfile = NYXLOOMD_DOCKERFILE.read_text(encoding="utf-8")
    _assert_mdt_base_pin(dockerfile, target, entry)


def test_tag_only_mdt_base_is_rejected():
    target = _target("nyxloom", "oci.mdt-base")
    entry = _record("nyxloom")["targets"]["oci.mdt-base"]
    reverted = f"ARG NYXLOOM_BASE={entry['image']}:{entry['tag']}\nFROM ${{NYXLOOM_BASE}}\n"
    with pytest.raises(AssertionError):
        _assert_mdt_base_pin(reverted, target, entry)


def test_wheelbuild_python_literal_matches_its_cmru_record_and_age_window():
    """The external wheel builder uses its 14-day-vetted mirror tag and digest."""
    target_id = "oci.python-wheelbuild"
    target = _target("nyxloom", target_id)
    record = _record("nyxloom")
    entry = record["targets"][target_id]
    oci = target["oci"]
    assert target["constraint"] == "*"
    assert oci["selection"] == "rolling"
    assert target["resolved"]["sources"]["oci"]["digest"] == entry["digest"]
    assert target["resolved"]["sources"]["oci"]["tag"] == entry["tag"]

    dockerfile = NYXLOOMD_DOCKERFILE.read_text(encoding="utf-8")
    _assert_wheelbuild_python_pin(dockerfile, entry, oci)

    window = _age_window_days(target)
    assert window == 14
    assert target["resolved"]["age_window_days"] == window
    cutoff = _parse_time(record["resolved_at"]) - timedelta(days=window)
    assert _parse_time(entry["released_at"]) <= cutoff, (
        f"{entry['tag']} is newer than the {window}-day cutoff {cutoff.isoformat()}"
    )


def test_tag_only_wheelbuild_python_base_is_rejected():
    entry = _record("nyxloom")["targets"]["oci.python-wheelbuild"]
    oci = _target("nyxloom", "oci.python-wheelbuild")["oci"]
    reverted = (
        "ARG PYTHON_RELEASE=3.14.9\n"
        "ARG PYTHON_IMAGE_DIGEST=3.14.9-slim\n"
        "FROM mirror.gcr.io/library/python:3.14.9-slim AS wheelbuild\n"
    )
    with pytest.raises(AssertionError):
        _assert_wheelbuild_python_pin(reverted, entry, oci)


# --- the base comes from the record, not from a Dockerfile line -----------------------------

def test_the_dockerfile_carries_no_fixed_node_image():
    """D4: the base is a BUILD ARG fed by the resolver's record."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    code = "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )
    assert not re.search(r"^FROM\s+node:", code, re.MULTILINE), (
        "a fixed `FROM node:...` pins the base outside the resolver's record"
    )
    assert "ARG NODE_IMAGE" in code
    assert re.search(r"^FROM\s+\$\{NODE_IMAGE\}", code, re.MULTILINE)
    # The stage name is the contract other stages copy from; a rename would
    # silently break every COPY --from=node-source below it.
    assert re.search(r"^FROM\s+\$\{NODE_IMAGE\}\s+AS\s+node-source$", code, re.MULTILINE)


def test_the_generated_images_env_carries_a_released_minor():
    """D5: the committed record ends in `-slim` and names a full 26.x.y version."""
    assert IMAGES_ENV.is_file(), (
        "infra/agent-cli/images.env is rendered by `cmru versions resolve nyxloom`; "
        "it is committed alongside versions/oci-images.json, so a missing file means "
        "the resolution was never run or was never committed"
    )
    values = _env_values()
    # A full `26.<minor>.<patch>` and the `-slim` suffix: the shape a SemVer target
    # produces. The exact patch is NOT asserted here -- it moves on a legitimate
    # resolve; agreement with the committed record is what this module pins.
    assert re.fullmatch(r"docker\.io/library/node:26\.\d+\.\d+-slim", values["NODE_IMAGE"]), values


def _env_values() -> dict[str, str]:
    """`KEY=value` pairs of the rendered images.env (comments and blanks dropped)."""
    return dict(
        line.split("=", 1)
        for line in IMAGES_ENV.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    )


def test_the_generated_images_env_agrees_with_the_versions_record():
    """A generated file committed beside its record must not disagree with it.

    `versions/oci-images.json` and `images.env` are two views of ONE resolve; a
    hand-edit of either is exactly the drift the record exists to prevent, and
    the resolve rewrites both, so disagreement means one was edited by hand.
    """
    record = _record("nyxloom")
    entry = record["targets"]["oci.node-agent"]
    values = _env_values()
    assert values["NODE_IMAGE"] == f"{entry['image']}:{entry['tag']}", (
        f"images.env NODE_IMAGE {values['NODE_IMAGE']!r} disagrees with the record's "
        f"{entry['image']}:{entry['tag']!r}; both are written by one resolve"
    )
    assert entry["tag"].endswith("-slim")
    assert re.fullmatch(r"26\.\d+\.\d+", entry["version"]), entry["version"]


# --- the trap does not come back in ANY OCI target we resolve --------------------------------

def _oci_targets(project: str) -> dict[str, dict]:
    document = tomllib.loads((REPO / project / "cmru.toml").read_text(encoding="utf-8"))
    targets = document["versions"]["targets"]
    return {
        target_id: target for target_id, target in targets.items()
        if isinstance(target, dict) and "oci" in target and "constraint" in target
    }


# Targets whose LOWER bound is this estate's own `-r<N>` release spelling. cmru's
# SemVer subset reads `1.61.0-r6` itself as a prerelease (stable = 0), so this
# family is already ordered below any stable `2.0.0`, and the image is one WE
# publish (ghcr), whose tag list carries no Docker Hub multi-arch variant
# suffixes. Named one by one rather than detected: a new target cannot join this
# list by accident, and P2's brief explicitly leaves these two alone.
OWN_RELEASE_SPELLING = {("nyxloom", "oci.pwmcp"), ("topos", "oci.pwmcp")}


def test_an_upper_bound_on_an_oci_target_excludes_prereleases():
    """D6(c): `<X` admits `X.0.0-alpha...`; `<X.0.0-0` does not.

    `tls-edge` measured this the expensive way: `>=3.7.0,<3.8.0` resolved traefik
    to `v3.8.0-windowsservercore-ltsc2025` -- a WINDOWS multi-arch variant tag --
    because cmru's `{version}` group captures any hyphenated suffix and a
    prerelease sorts below its release, so `>=3.7.0` admitted it.
    """
    semver = _semver()
    assert semver.version_satisfies("3.8.0-windowsservercore-ltsc2025", ">=3.7.0,<3.8.0-0") is False
    assert semver.version_satisfies("3.7.20", ">=3.7.0,<3.8.0-0") is True
    # And the spelling that produced the defect, so the regression is pinned.
    assert semver.version_satisfies("3.8.0-windowsservercore-ltsc2025", ">=3.7.0,<3.8.0") is True

    offenders = []
    for project in ("nyxloom", "tls-edge", "pwmcp"):
        for target_id, target in _oci_targets(project).items():
            if (project, target_id) in OWN_RELEASE_SPELLING:
                continue
            for part in (piece.strip() for piece in target["constraint"].split(",")):
                if part.startswith("<") and not part.endswith("-0"):
                    offenders.append(f"{project}:{target_id}: {target['constraint']}")
    assert not offenders, (
        "an OCI target's upper bound admits prereleases (and with a `{version}` "
        "template, Docker Hub's variant suffixes): write `<X.0.0-0`. Offenders: "
        + "; ".join(offenders)
    )

    # The exemption is not a loophole: those targets carry an `-r<N>` lower bound
    # TODAY, and the moment one stops doing so it loses the reason it is exempt.
    for project, target_id in OWN_RELEASE_SPELLING:
        constraint = _oci_targets(project).get(target_id, {}).get("constraint", "")
        assert re.match(r">=[0-9.]*-r[0-9]+\b", constraint), (project, target_id, constraint)


def test_a_template_suffix_outside_the_version_group_keeps_the_variant_tags_out():
    """The one case where a bare `<` is safe against VARIANT tags -- and not against prereleases.

    `pwmcp`'s playwright target is `v{version}-noble`: the literal `-noble` sits
    after the `{version}` group, so a Docker Hub variant tag such as
    `v1.62.0-windowsservercore` matches NO template. That half is safe with any
    upper bound; the OTHER half is not, and the second pair below states it, so
    the argument cannot be reused for a `{version}`-only template like traefik's.
    """
    semver = _semver()

    def _template_capture(template: str, raw: str) -> str | None:
        """cmru's `{version}` group is `(?P<version>.+?)`; it is the only placeholder."""
        prefix, _, suffix = template.partition("{version}")
        if not (raw.startswith(prefix) and raw.endswith(suffix)):
            return None
        inner = raw[len(prefix):len(raw) - len(suffix) if suffix else None]
        return inner or None

    constraint = ">=1.62.0,<2.0.0"
    assert _template_capture("v{version}-noble", "v1.62.0-windowsservercore") is None
    noble = _template_capture("v{version}-noble", "v1.62.0-noble")
    assert noble == "1.62.0"
    assert semver.version_satisfies(noble, constraint) is True
    # The trap a template suffix cannot save: a bare upper bound accepts a
    # prerelease, so a `{version}`-only template would capture its suffix.
    variant_constraint = ">=3.7.0,<3.8.0"
    variant = _template_capture("v{version}", "v3.8.0-windowsservercore-ltsc2025")
    assert variant == "3.8.0-windowsservercore-ltsc2025"
    assert semver.version_satisfies(variant, variant_constraint) is True
    # And the suffix does NOT rescue the upper bound: `v2.0.0-alpha-noble` matches
    # this template and is admitted by `<2.0.0` (a prerelease sorts BELOW its
    # release, so only an UPPER bound can exclude it -- a lower bound like
    # `>=1.62.0` already excludes `1.62.0-alpha` for the same reason). These
    # are the two spellings the `-0` in the file exists to choose between.
    suffix_prerelease = _template_capture("v{version}-noble", "v2.0.0-alpha-noble")
    assert suffix_prerelease == "2.0.0-alpha"
    assert semver.version_satisfies(suffix_prerelease, constraint) is True
    excluding_constraint = ">=1.62.0,<2.0.0-0"
    assert _template_capture("v{version}-noble", "v2.0.0-alpha-noble") == suffix_prerelease
    assert semver.version_satisfies(suffix_prerelease, excluding_constraint) is False
    stable = _template_capture("v{version}-noble", "v1.62.0-noble")
    assert stable == "1.62.0"
    assert semver.version_satisfies(stable, excluding_constraint) is True
    # The lower bound already rejects the prerelease of its own release.
    assert semver.version_satisfies("1.62.0-alpha", constraint) is False
    # `-0` closes the ceiling's prereleases only; an intermediate minor is inside
    # the range and its prerelease still satisfies the constraint.
    assert semver.version_satisfies("1.63.0-rc1", excluding_constraint) is True


# --- the RECORD reaches the build that actually publishes -------------------------------

def _load_build_push():
    """`build-push.py` is a script, not an importable package module."""
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("nyxloom_build_push", BUILD_PUSH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_bake_target_forwards_the_node_image_from_the_record():
    """D4 (reachability): `docker-bake.hcl` is what `build-push.py` bakes, so the
    `NODE_IMAGE` build arg must be supplied THERE. Without this the manual
    `docker build` in the README works while the RELEASE path fails at
    `FROM ${NODE_IMAGE}` -- a base chosen by nothing on the only build that ships.

    Either half turns this red when reverted: drop `NODE_IMAGE` from the target's
    `args` and the Dockerfile's defaultless ARG goes unset; add a `variable
    "NODE_IMAGE" { default = ... }` and a hand-typed version is back.
    """
    code = "\n".join(
        line for line in BAKE_FILE.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )
    assert re.search(r'NODE_IMAGE\s*=\s*"\$\{NODE_IMAGE\}"', code), (
        "the nyxloom-agent-cli bake target must forward NODE_IMAGE as a build arg"
    )
    # No default: a literal here is the hand-typed base version the record replaces.
    assert not re.search(r'variable\s+"NODE_IMAGE"\s*\{[^}]*default', code, re.DOTALL), (
        "NODE_IMAGE must have NO bake-file default; it comes from images.env"
    )
    source = BUILD_PUSH.read_text(encoding="utf-8")
    assert '"NODE_IMAGE": agent_cli_node_image()' in source, (
        "build-push.py must read NODE_IMAGE from images.env and export it to bake"
    )


def test_build_push_reads_the_node_image_from_the_record_and_refuses_without_it():
    """The value comes from the committed record; absence FAILS, never defaults."""
    import tempfile

    module = _load_build_push()
    assert module.agent_cli_node_image() == _env_values()["NODE_IMAGE"]
    # A record with no NODE_IMAGE is a configuration error (fail() exits 1), not
    # an empty string handed to `FROM ${NODE_IMAGE}` one layer later.
    with tempfile.TemporaryDirectory() as directory:
        empty = Path(directory) / "images.env"
        empty.write_text("# only comments\n", encoding="utf-8")
        module.AGENT_CLI_IMAGES_ENV = empty
        with pytest.raises(SystemExit) as exited:
            module.agent_cli_node_image()
        assert exited.value.code == 1, "an absent NODE_IMAGE must fail loudly (exit 1)"
