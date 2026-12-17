"""The release contract: what the bundle carries and what the installer declares.

These oracles bind two declarations that must not drift apart -- the bundle
allowlist and the installer's own inputs -- and they assert the one thing a
release of this project must never contain: site content, a database, an export
or a credential. They run offline; nothing here builds a bundle or starts a
container, so they execute in the project's registered tester-unified lane next
to the render tests.

Every oracle here can FAIL when its behaviour is reverted:
``[archive] keep`` is applied (not merely read) by the member model, so dropping
it loses ``bootstrap.env``, and ``[copy] dirs`` really is expanded, so adding
``imports`` or a data file to it is caught by name.
"""
from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path
from tomllib import TOMLDecodeError

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "tools"))
import bundle_wheels  # noqa: E402

CMRU = tomllib.loads((PROJECT / "cmru.toml").read_text(encoding="utf-8"))
BUNDLE = tomllib.loads((PROJECT / "bundle.toml").read_text(encoding="utf-8"))
INSTALLER = CMRU["project"]["installer"]

# cmru's own hard-exclude class (cmru/src/cmru/bundle.py `_HARD_EXCLUDE_SUFFIXES`
# and `_HARD_EXCLUDE_NAMES`). Modelled here because the two SOURCE files this
# project must ship are in it, and the bundle keeps them by declaration.
_HARD_EXCLUDE_SUFFIXES = (".toml", ".env")
_HARD_EXCLUDE_NAMES = frozenset({".git", ".ciu", "ciu.env", "__pycache__"})

# What a release of this project must NEVER carry, independent of the allowlist.
# Content classes first (an export, a dump, an upload bundle), then the CIU
# artifacts a running checkout generates, then credentials.
_FORBIDDEN_SUFFIXES = (
    ".wpress", ".xml", ".sql", ".gz", ".zip", ".dump", ".csv", ".sqlite", ".db",
)
_FORBIDDEN_NAMES = frozenset({
    "bootstrap.env.local",
    "ciu.env",
    "ciu.compose.yml",
    "ciu.global.toml",
    "ciu.global.instance.toml.j2",
    "ciu.instance.generated.toml",
    ".cmru-installer-sync.json",
})
_FORBIDDEN_PARTS = frozenset({".ciu", ".git"})

# The imports/ slot ships these two files and nothing else.
_IMPORTS_PLACEHOLDERS = ("imports/README.md", "imports/.gitignore")


def _kept(rel: str) -> bool:
    keep = BUNDLE["archive"]["keep"]
    return rel in keep


def _copy_members() -> list[str]:
    """The bundle-relative members the allowlist produces, under cmru's rules.

    A ``[copy] files`` entry lands at its BASENAME (cmru ``copy_sources``), a
    ``[copy] dirs`` entry expands every file below it. Hard-excluded names are
    dropped unless ``[archive] keep`` names them.
    """
    members: list[str] = []
    for raw in BUNDLE["copy"]["files"]:
        rel = Path(raw).name
        if _kept(rel) or (
            not any(rel.endswith(suffix) for suffix in _HARD_EXCLUDE_SUFFIXES)
            and rel not in _HARD_EXCLUDE_NAMES
        ):
            members.append(rel)
    for raw in BUNDLE["copy"]["dirs"]:
        root = PROJECT / raw
        assert root.is_dir(), f"[copy] dirs entry {raw!r} is not a directory: {root}"
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(PROJECT).as_posix()
            if _kept(rel) or (
                not any(rel.endswith(suffix) for suffix in _HARD_EXCLUDE_SUFFIXES)
                and not (_FORBIDDEN_PARTS & set(Path(rel).parts))
                and path.name not in _HARD_EXCLUDE_NAMES
            ):
                members.append(rel)
    return members


def _forbidden(rel: str) -> str:
    """Why this bundle member is forbidden, or '' when it is fine."""
    path = Path(rel)
    if path.parts and _FORBIDDEN_PARTS & set(path.parts):
        return "CIU/git state directory"
    if path.name in _FORBIDDEN_NAMES:
        return "generated or host-owned file"
    for suffix in _FORBIDDEN_SUFFIXES:
        if path.name.endswith(suffix):
            return f"{suffix} content/archive class"
    if rel.startswith("imports/") and rel not in _IMPORTS_PLACEHOLDERS:
        return "an imports/ entry that is not the placeholder"
    return ""


STACK_INPUTS = (
    "VERSION",
    "ciu.toml.j2",
    "ciu.compose.yml.j2",
    "ciu.compose.init.yml.j2",
    "ciu.compose.configure.yml.j2",
    "ciu.defaults.toml.j2",
    "ciu.global.defaults.toml.j2",
    "bootstrap.sh",
    "bootstrap.env",
    "run-gate.toml",
    ".gitignore",
    "README.md",
    "CHANGES.md",
)


def test_bundle_carries_the_stack_inputs_under_its_own_exclusion_rules():
    members = _copy_members()
    missing = [rel for rel in STACK_INPUTS if rel not in members]
    assert not missing, (
        "the bundle would omit " + ", ".join(missing) + ". `bootstrap.env` and `run-gate.toml` "
        "are cmru hard-exclude class (.env / .toml) SOURCES, so [archive] keep must name both."
    )
    # `imports/` and `manifest.json` are NOT copy inputs: the stage step writes the
    # placeholder and the manifest step writes the manifest. test_imports_placeholder_is_
    # exactly_what_the_stage_step_writes witnesses the first; this pins the second.
    assert BUNDLE["manifest"]["name"] == "manifest.json"
    # The keep list is what makes the two source files survive; the assertion above
    # fails without it, so this pins WHY it is there rather than repeating it.
    assert BUNDLE["archive"]["keep"] == ["bootstrap.env", "run-gate.toml"]


def test_bundle_members_carry_no_content_database_or_secret():
    members = _copy_members()
    refused = {rel: reason for rel in members if (reason := _forbidden(rel))}
    assert not refused, "the bundle would carry forbidden member(s): " + "; ".join(
        f"{rel} ({reason})" for rel, reason in sorted(refused.items())
    )
    # `imports/` must never be a copy input: a copy FILE lands at its basename
    # (imports/README.md would overwrite the root README.md), and a copy DIR of
    # imports/ would archive whatever export the operator keeps there.
    copy_inputs = [*BUNDLE["copy"]["files"], *BUNDLE["copy"]["dirs"]]
    assert not [raw for raw in copy_inputs if raw == "imports" or raw.startswith("imports/")], (
        "imports must be written by the stage step, not copied: " + str(copy_inputs)
    )
    # Maintainer tooling and the project's own gate never reach an operator's
    # instance: the bundle is the product, and tests/ needs the ciu source tree.
    for rel in members:
        assert not rel.startswith(("tests/", "tools/", "dist/", "bundle/")), rel


def test_installer_wheels_are_ciu_and_its_runtime_closure():
    wheels = INSTALLER["wheels"]
    distributions = [entry["distribution"] for entry in wheels]
    assert len(distributions) == len(set(distributions)), distributions
    assert "ciu" in distributions, distributions
    # ciu imports cli_extended at module import time; an offline
    # `pip install --no-index --require-hashes` of ciu alone cannot resolve.
    assert "cli-extended" in distributions, distributions
    for entry in wheels:
        assert entry["path"].startswith("wheels/"), entry
        assert entry["path"].endswith("-*.whl"), entry
    # The generator whose closure this list mirrors must agree that these are
    # the two first-party distributions and nothing else.
    assert bundle_wheels.FIRST_PARTY == {"ciu", "cli-extended"}


def test_installer_requires_git_and_the_documented_instance_root():
    # CIU-163 (open): a standalone CIU root that is not a git repository cannot
    # run `ciu env generate` or `ciu up`, so the adapter creates the identity
    # and `git` is a required command.
    assert "git" in INSTALLER["required_commands"], INSTALLER["required_commands"]
    assert INSTALLER["required_commands"] == ["python3", "docker", "git"]
    assert INSTALLER["install_dir_system"] == "/srv/wp-aio-instance"
    assert INSTALLER["install_dir_user"] == "wp-aio-instance"
    assert INSTALLER["stable_dir"] == "stack"
    assert INSTALLER["asset_suffix"] == ".tar.xz"
    assert INSTALLER["manifest_name"] == "manifest.json"
    # get.py resolves the adapter INSIDE the release tree, so installer/ must be
    # a copy input; without it every install aborts before writing anything.
    assert INSTALLER["entrypoint"] == "installer/adapter.py"
    assert "installer" in BUNDLE["copy"]["dirs"]
    assert (PROJECT / INSTALLER["entrypoint"]).is_file()


def test_the_adapter_is_what_writes_the_wp_aio_launcher():
    sys.path.insert(0, str(PROJECT / "installer"))
    import adapter  # noqa: PLC0415

    # `wp-aio` is not a venv console script (this project ships no Python package
    # and get.py refuses a LAUNCHERS entry whose venv/bin script is absent), so
    # the adapter owns it while the installer owns `ciu`.
    assert INSTALLER["launchers"] == ["ciu"]
    assert INSTALLER["stub_launchers"] == ["ciu"]
    assert adapter.LAUNCHER == "wp-aio"
    assert adapter.STACK_DIR == INSTALLER["stable_dir"]


def test_launcher_names_are_the_ones_the_install_guide_names():
    install = (PROJECT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    for name in ("bin/ciu", "bin/wp-aio", "stack/ciu"):
        assert name in install, f"INSTALL.md does not name {name}"
    assert INSTALLER["install_dir_system"] in install, (
        "INSTALL.md must name the real system install root"
    )
    # A guide that names a path the installer does not create is worse than no
    # guide: `stack` is the stable dir, `bin` is where launchers land.
    assert f"<root>/{INSTALLER['stable_dir']} " in install or "stack/" in install


def test_version_and_the_publish_step_agree_on_the_retained_inventory():
    version = (PROJECT / "VERSION").read_text(encoding="utf-8")
    assert version == version.strip() + "\n", repr(version)
    assert not any(char.isspace() for char in version.strip()), repr(version)
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", version.strip()), version
    assert CMRU["project"]["version"] == {"strategy": "file:VERSION", "bump": "conventional"}
    assert BUNDLE["archive"]["version_env"] == "WP_AIO_VERSION"
    assert bundle_wheels.version_env() == f"WP_AIO_VERSION={version.strip()}"

    publish = CMRU["steps"]["push"]["commands"][0]["argv"]
    assert publish[:3] == ["cmru", "handler", "tarball-publish"]
    version_file = publish[publish.index("--version-file") + 1]
    extra_asset = publish[publish.index("--extra-asset") + 1]
    assert version_file == "dist/VERSION"
    # get.py must ride along as its own asset under its own name: INSTALL's
    # `get.py install --version` would 404 on a dist/README or dist/VERSION.
    assert extra_asset == "dist/get.py"
    declared = [f"{variant['name']}={variant['label']}" for variant in CMRU["project"]["variants"]]
    published = [publish[i + 1] for i, item in enumerate(publish) if item == "--variant"]
    assert published == declared, (published, declared)
    glob = publish[publish.index("--glob") + 1]
    import fnmatch  # noqa: PLC0415

    for variant in CMRU["project"]["variants"]:
        asset = BUNDLE["archive"]["name_template"].format(version="0.1.0", variant=variant["name"])
        assert fnmatch.fnmatchcase(asset, glob), asset


def test_imports_placeholder_is_exactly_what_the_stage_step_writes(tmp_path):
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    bundle_wheels.write_imports_placeholder(bundle_dir)
    written = sorted(
        path.relative_to(bundle_dir).as_posix() for path in (bundle_dir / "imports").iterdir()
    )
    assert written == sorted(_IMPORTS_PLACEHOLDERS), written
    # The refusal is the witness: a bundle imports/ holding an operator's export
    # must fail the build, not ride into a release asset.
    (bundle_dir / "imports" / "site.wpress").write_bytes(b"PK\x03\x04")
    try:
        bundle_wheels.write_imports_placeholder(bundle_dir)
    except SystemExit as refusal:
        assert refusal.code == 1, refusal.code
    else:  # pragma: no cover - the assertion above fails the test first
        raise AssertionError("stage accepted an archive in imports/")


def test_the_declared_ciu_floor_names_the_mode_feature():
    floor = bundle_wheels.CIU_MODE_FLOOR
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", floor), floor
    header = "\n".join(
        line
        for line in (PROJECT / "requirements-bundle.txt").read_text(encoding="utf-8").splitlines()
        if line.startswith("#")
    )
    assert f">={floor}" in header, header
    assert "CIU-249" in header, header
    assert "--mode" in header, header
    # The floor is fetch-time policy, so the fetcher must consume the same value.
    assert "floor=CIU_MODE_FLOOR" in (PROJECT / "tools" / "bundle_wheels.py").read_text(
        encoding="utf-8"
    )
    install = (PROJECT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    assert floor in install, f"INSTALL.md does not state the ciu >={floor} floor"


def test_the_committed_get_py_is_this_configs_render():
    rendered = (PROJECT / "get.py").read_text(encoding="utf-8")
    expected = {
        "ENTRYPOINT": INSTALLER["entrypoint"],
        "INSTALL_DIR_SYSTEM": INSTALLER["install_dir_system"],
        "INSTALL_DIR_USER": INSTALLER["install_dir_user"],
        "STABLE_DIR": INSTALLER["stable_dir"],
        "ASSET_SUFFIX": INSTALLER["asset_suffix"],
        "MANIFEST_NAME": INSTALLER["manifest_name"],
        "TAG_PREFIX": CMRU["project"]["prefix"],
    }
    for key, value in expected.items():
        match = re.search(rf'^{key}\s*=\s*"([^"]*)"', rendered, flags=re.MULTILINE)
        assert match is not None, f"get.py has no {key} constant"
        assert match.group(1) == value, (key, match.group(1), value)
    for key, value in (
        ("LAUNCHERS", INSTALLER["launchers"]),
        ("STUB_LAUNCHERS", INSTALLER["stub_launchers"]),
        ("REQUIRED_COMMANDS", INSTALLER["required_commands"]),
    ):
        match = re.search(rf"^{key}: List\[str\] = (\[.*\])$", rendered, flags=re.MULTILINE)
        assert match is not None, f"get.py has no {key} list"
        assert eval(match.group(1)) == value, (key, match.group(1), value)  # noqa: S307
    wheel_specs = [
        [entry["path"], entry["distribution"]] for entry in INSTALLER["wheels"]
    ]
    match = re.search(r"^WHEEL_SPECS: List\[Tuple\[str, str\]\] = (\[.*\])$", rendered, flags=re.MULTILINE)
    assert match is not None, "get.py has no WHEEL_SPECS list"
    assert eval(match.group(1)) == wheel_specs, (match.group(1), wheel_specs)  # noqa: S307
    variants = [{"name": variant["name"], "label": variant["label"]}
                for variant in CMRU["project"]["variants"]]
    match = re.search(r"^VARIANTS: List\[dict\] = (\[.*\])  #", rendered, flags=re.MULTILINE)
    assert match is not None, "get.py has no VARIANTS list"
    assert eval(match.group(1)) == variants, (match.group(1), variants)  # noqa: S307
    # The extension shim is inlined by the render; a stale get.py would ship the
    # previous allowlist logic while cmru.toml says otherwise.
    assert "_bundle_contract_install_wheels" in rendered


def test_bundle_config_is_parseable_by_the_shipped_schema():
    """The section shape cmru's bundle parser accepts: no unknown keys, files vs dirs."""
    try:
        tomllib.loads((PROJECT / "bundle.toml").read_text(encoding="utf-8"))
        tomllib.loads((PROJECT / "cmru.toml").read_text(encoding="utf-8"))
    except TOMLDecodeError as exc:  # pragma: no cover - a syntax error is not the subject
        raise AssertionError(exc) from exc
    assert set(BUNDLE) == {"project_root", "dist_dir", "bundle_dir", "archive", "vendor",
                           "stage", "manifest", "copy"}
    assert set(BUNDLE["copy"]) == {"files", "dirs"}
    # A directory listed under `files` is a build error (cmru copies a file to
    # its basename); keep the two keys disjoint and directory-free.
    for raw in BUNDLE["copy"]["files"]:
        assert (PROJECT / raw).is_file(), f"copy.files entry {raw!r} is not a file"
    for raw in BUNDLE["copy"]["dirs"]:
        assert (PROJECT / raw).is_dir(), f"copy.dirs entry {raw!r} is not a directory"
    assert BUNDLE["stage"]["argv"][1] == "../../tools/bundle_wheels.py"
    assert (PROJECT / "tools" / "bundle_wheels.py").is_file()
