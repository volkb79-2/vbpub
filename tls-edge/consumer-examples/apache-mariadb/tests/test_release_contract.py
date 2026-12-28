"""The release contract: what the bundle carries and what the installer declares.

These oracles bind two declarations that must not drift apart -- the bundle
allowlist and the installer's own inputs -- and they assert the one thing a
release of this project must never contain: site content, a database, a
credential or a webroot. They run offline; nothing here builds a bundle or
starts a container, so they execute in the project's registered tester-unified
lane next to the render tests.

Every oracle here can FAIL when its behaviour is reverted:
``[archive] keep`` is applied (not merely read) by the member model, so dropping
it loses ``bootstrap.env``, and ``[copy] dirs`` really is expanded, so adding
``vol-web-html`` or a data file to it is caught by name.
"""
from __future__ import annotations

import fnmatch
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
_HARD_EXCLUDE_NAMES = frozenset({".git", ".ciu", "ciu.env", "__pycache__", "vol-web-html"})

# What a release of this project must NEVER carry, independent of the allowlist.
# Content classes first (a web page, a dump, an upload bundle), then the CIU
# artifacts a running checkout generates, then credentials.
_FORBIDDEN_SUFFIXES = (
    ".php.tmp", ".sql", ".dump", ".gz", ".zip", ".wpress", ".csv", ".sqlite", ".db",
)
_FORBIDDEN_NAMES = frozenset({
    "bootstrap.env.local",
    "ciu.env",
    "ciu.compose.yml",
    "ciu.global.toml",
    "ciu.global.instance.toml.j2",
    "ciu.instance.generated.toml",
    ".cmru-installer-sync.json",
    "index.php",
    "site-config.json",
})
_FORBIDDEN_PARTS = frozenset({".ciu", ".git", "vol-web-html", "dist", "bundle", "tests", "tools"})

# Version prose in the published headline: a dotted release, a minor-line
# placeholder (3.x), a product version or a schema-number phrase.
_VERSION = re.compile(
    r"\d+\.\d+"               # 3.2, 4.0.1
    r"|[0-9]+\.x"             # 3.x
    r"|\bv[0-9]+(?:\.\d+)?\b"  # v4, v4.0
    r"|\bschema\s+[0-9]+\b"    # schema 2
)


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
        return "CIU/git/runtime state directory"
    if path.name in _FORBIDDEN_NAMES:
        return "generated, host-owned or site-content file"
    for suffix in _FORBIDDEN_SUFFIXES:
        if path.name.endswith(suffix):
            return f"{suffix} content/archive class"
    return ""


STACK_INPUTS = (
    "VERSION",
    "get.py",
    "README.md",
    "ciu.compose.yml.j2",
    "ciu.compose.init.yml.j2",
    "ciu.compose.configure.yml.j2",
    "ciu.defaults.toml.j2",
    "ciu.global.defaults.toml.j2",
    "bootstrap.sh",
    "bootstrap.env",
    "run-gate.toml",
    ".gitignore",
    "docs/INSTALL.md",
    "docs/SECURITY.md",
    "docs/DESIGN.md",
    "hooks/_csp_core.py",
    "hooks/_import_core.py",
    "hooks/configure_site.sh",
    "hooks/content_csp.py",
    "hooks/db_common.sh",
    "hooks/domain_set.py",
    "hooks/import_content.py",
    "hooks/init_db.sh",
    "hooks/validate_public_host.py",
    "web/Dockerfile",
    "web/mod_forwarded_ssl.c",
    "templates/apache-site.conf.j2",
    "templates/healthz.txt.j2",
    "templates/site-index.php",
    "php/Dockerfile",
    "php/zz-site.ini",
    "versions/oci-images.json",
    "installer/adapter.py",
)


def test_bundle_carries_the_stack_inputs_under_its_own_exclusion_rules():
    members = _copy_members()
    missing = [rel for rel in STACK_INPUTS if rel not in members]
    assert not missing, (
        "the bundle would omit " + ", ".join(missing) + ". `bootstrap.env` and `run-gate.toml` "
        "are cmru hard-exclude class (.env / .toml) SOURCES, so [archive] keep must name both."
    )
    assert BUNDLE["manifest"]["name"] == "manifest.json"
    assert BUNDLE["archive"]["keep"] == ["bootstrap.env", "run-gate.toml"]


def test_bundle_members_carry_no_content_database_or_secret():
    members = _copy_members()
    refused = {rel: reason for rel in members if (reason := _forbidden(rel))}
    assert not refused, "the bundle would carry forbidden member(s): " + "; ".join(
        f"{rel} ({reason})" for rel, reason in sorted(refused.items())
    )
    # The webroot hostdir must never be a copy input: ciu creates it per instance
    # and the operator fills it with their own content.
    copy_inputs = [*BUNDLE["copy"]["files"], *BUNDLE["copy"]["dirs"]]
    assert not [raw for raw in copy_inputs if raw == "vol-web-html" or raw.startswith("vol-web-html/")], (
        "vol-web-html must never be copied: " + str(copy_inputs)
    )
    for rel in members:
        assert not rel.startswith(("tests/", "tools/", "dist/", "bundle/")), rel


def test_installer_wheels_are_ciu_and_its_runtime_closure():
    wheels = INSTALLER["wheels"]
    distributions = [entry["distribution"] for entry in wheels]
    assert len(distributions) == len(set(distributions)), distributions
    assert "ciu" in distributions and "cli-extended" in distributions, distributions
    for entry in wheels:
        assert entry["path"].startswith("wheels/"), entry
        assert entry["path"].endswith("-*.whl"), entry
    assert bundle_wheels.FIRST_PARTY == {"ciu", "cli-extended"}
    # The declared wheel distributions ARE the requirements closure plus the two
    # first-party wheels: a distribution added on one side only is a drift.
    pinned = {
        bundle_wheels.normal_name(line.split("==", 1)[0])
        for line in (PROJECT / "requirements-bundle.txt").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    }
    declared = {
        bundle_wheels.normal_name(entry["distribution"])
        for entry in wheels if entry["distribution"] not in bundle_wheels.FIRST_PARTY
    }
    assert declared == pinned, (declared, pinned)


def test_installer_requires_git_and_the_documented_instance_root():
    assert "git" in INSTALLER["required_commands"], INSTALLER["required_commands"]
    assert INSTALLER["required_commands"] == ["python3", "docker", "git"]
    assert INSTALLER["install_dir_system"] == "/srv/apache-mariadb-instance"
    assert INSTALLER["install_dir_user"] == "apache-mariadb-instance"
    assert INSTALLER["stable_dir"] == "stack"
    assert INSTALLER["asset_suffix"] == ".tar.xz"
    assert INSTALLER["manifest_name"] == "manifest.json"
    assert INSTALLER["entrypoint"] == "installer/adapter.py"
    assert "installer" in BUNDLE["copy"]["dirs"]
    assert (PROJECT / INSTALLER["entrypoint"]).is_file()


def test_the_adapter_is_what_writes_the_apache_mariadb_launcher():
    sys.path.insert(0, str(PROJECT / "installer"))
    import adapter  # noqa: PLC0415

    assert INSTALLER["launchers"] == ["ciu"]
    assert INSTALLER["stub_launchers"] == ["ciu"]
    assert adapter.LAUNCHER == "apache-mariadb"
    assert adapter.STACK_DIR == INSTALLER["stable_dir"]
    # DEC-022: the adapter has no baked install root; the scope is an input.
    assert not hasattr(adapter, "SYSTEM_INSTALL_ROOT")
    assert adapter.SCOPE_ENV == "CMRU_INSTALLER_SCOPE"


def test_launcher_names_are_the_ones_the_install_guide_names():
    install = (PROJECT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    for name in ("bin/ciu", "bin/apache-mariadb", "stack/ciu"):
        assert name in install, f"INSTALL.md does not name {name}"
    assert INSTALLER["install_dir_system"] in install, (
        "INSTALL.md must name the default system install root"
    )
    assert "--root" in install, "INSTALL.md must document installing at another root"
    assert "Moving the instance" in install, "INSTALL.md must document moving an instance"
    assert "stack/" in install
    assert "apache-mariadb-update" in install, "INSTALL.md must document the auto-update timer"


def test_version_and_the_publish_step_agree_on_the_retained_inventory():
    version = (PROJECT / "VERSION").read_text(encoding="utf-8")
    assert version == version.strip() + "\n", repr(version)
    assert not any(char.isspace() for char in version.strip()), repr(version)
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", version.strip()), version
    assert CMRU["project"]["version"] == {"strategy": "file:VERSION", "bump": "conventional"}
    assert BUNDLE["archive"]["version_env"] == "APACHE_MARIADB_VERSION"
    assert bundle_wheels.version_env() == f"APACHE_MARIADB_VERSION={version.strip()}"

    publish = CMRU["steps"]["push"]["commands"][0]["argv"]
    assert publish[:3] == ["cmru", "handler", "tarball-publish"]
    version_file = publish[publish.index("--version-file") + 1]
    extra_asset = publish[publish.index("--extra-asset") + 1]
    assert version_file == "dist/VERSION"
    assert extra_asset == "dist/get.py"
    declared = [f"{variant['name']}={variant['label']}" for variant in CMRU["project"]["variants"]]
    published = [publish[i + 1] for i, item in enumerate(publish) if item == "--variant"]
    assert published == declared, (published, declared)
    assert publish[publish.index("--prefix") + 1] == CMRU["project"]["prefix"].removesuffix("-v")
    glob = publish[publish.index("--glob") + 1]
    for variant in CMRU["project"]["variants"]:
        asset = BUNDLE["archive"]["name_template"].format(version="0.1.0", variant=variant["name"])
        assert fnmatch.fnmatchcase(asset, glob), asset
    assert not fnmatch.fnmatchcase("apache-mariadb-v0.1.0.tar.xz", glob)


def test_the_build_step_declares_the_inventory_and_cleans_it():
    build = CMRU["steps"]["build"]
    argv = build["commands"][0]["argv"]
    assert argv[:3] == ["cmru", "handler", "bundle-build"]
    assert argv[argv.index("--name") + 1] == CMRU["project"]["id"]
    assert argv[argv.index("--variant") + 1] == "all"
    assert build["clean_dirs"] == ["dist"]
    assert build["required_env"] == [BUNDLE["archive"]["version_env"]]
    assert build["env_command"] == ["python3", "tools/bundle_wheels.py", "version-env"]
    retain = build["commands"][-1]["argv"]
    assert retain[1:] == ["tools/bundle_wheels.py", "retain", "dist"]
    assert CMRU["project"]["artifacts"] == ["tarball"]
    assert CMRU["project"]["release"]["artifact_dirs"] == ["dist"]


def test_the_declared_ciu_floor_names_the_mode_feature():
    floor = bundle_wheels.CIU_MODE_FLOOR
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", floor), floor
    header = "\n".join(
        line
        for line in (PROJECT / "requirements-bundle.txt").read_text(encoding="utf-8").splitlines()
        if line.startswith("#")
    )
    assert f">={floor}" in header, header
    assert "CIU-249" in header and "--mode" in header, header
    assert "floor=CIU_MODE_FLOOR" in (PROJECT / "tools" / "bundle_wheels.py").read_text(
        encoding="utf-8"
    )
    install = (PROJECT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    assert floor in install, f"INSTALL.md does not state the ciu >={floor} floor"


def test_release_notes_are_version_agnostic(monkeypatch):
    """The published headline is install/verify only; version prose lives in CHANGES."""
    argv = CMRU["steps"]["push"]["commands"][0]["argv"]
    assert argv[argv.index("--notes-env") + 1] == "APACHE_MARIADB_RELEASE_NOTES"
    notes = CMRU["env"][argv[argv.index("--notes-env") + 1]]
    assert _VERSION.search(notes) is None, notes
    assert "Breaking" not in notes
    assert "get.py install --variant py313" in notes
    assert "sha256sum -c" in notes
    assert "docs/INSTALL.md" in notes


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
    wheel_specs = [[entry["path"], entry["distribution"]] for entry in INSTALLER["wheels"]]
    match = re.search(
        r"^WHEEL_SPECS: List\[Tuple\[str, str\]\] = (\[.*\])$", rendered, flags=re.MULTILINE
    )
    assert match is not None, "get.py has no WHEEL_SPECS list"
    assert eval(match.group(1)) == wheel_specs, (match.group(1), wheel_specs)  # noqa: S307
    variants = [{"name": template_variant["name"], "label": template_variant["label"]}
                for template_variant in CMRU["project"]["variants"]]
    match = re.search(r"^VARIANTS: List\[dict\] = (\[.*\])  #", rendered, flags=re.MULTILINE)
    assert match is not None, "get.py has no VARIANTS list"
    assert eval(match.group(1)) == variants, (match.group(1), variants)  # noqa: S307
    # The extension shim is inlined by the render; a stale get.py would ship the
    # previous allowlist logic while cmru.toml says otherwise.
    assert "_bundle_contract_install_wheels" in rendered
    # The auto-update question is rendered from cmru.toml into the installer.
    question = INSTALLER["questions"][0]
    assert question["id"] == "auto_update_timer"
    assert f'"id": "{question["id"]}"' in rendered
    assert '"type": "bool"' in rendered and '"default": False' in rendered


def test_auto_update_question_grammar_is_a_boolean_default_off():
    questions = INSTALLER["questions"]
    assert len(questions) == 1
    question = questions[0]
    assert question["id"] == "auto_update_timer"
    assert question["type"] == "bool"
    assert question["default"] is False


def test_bundle_config_is_parseable_by_the_shipped_schema():
    try:
        tomllib.loads((PROJECT / "bundle.toml").read_text(encoding="utf-8"))
        tomllib.loads((PROJECT / "cmru.toml").read_text(encoding="utf-8"))
    except TOMLDecodeError as exc:  # pragma: no cover - a syntax error is not the subject
        raise AssertionError(exc) from exc
    assert set(BUNDLE) == {"project_root", "dist_dir", "bundle_dir", "archive", "vendor",
                           "stage", "manifest", "copy"}
    assert set(BUNDLE["copy"]) == {"files", "dirs"}
    for raw in BUNDLE["copy"]["files"]:
        assert (PROJECT / raw).is_file(), f"copy.files entry {raw!r} is not a file"
    for raw in BUNDLE["copy"]["dirs"]:
        assert (PROJECT / raw).is_dir(), f"copy.dirs entry {raw!r} is not a directory"
    assert BUNDLE["stage"]["argv"][1] == "../../tools/bundle_wheels.py"
    assert (PROJECT / "tools" / "bundle_wheels.py").is_file()
    # bundle_dir is a strict descendant of dist_dir (cmru resolves `bundle/`
    # under `dist/`), which is what makes `../../tools` in [stage].argv the
    # project's own tools/ directory.
    assert BUNDLE["dist_dir"] == "dist" and BUNDLE["bundle_dir"] == "bundle"
    assert (PROJECT / "tools" / "bundle_contract.py").is_file()
    assert "web" in BUNDLE["copy"]["dirs"], BUNDLE["copy"]["dirs"]


def test_vendored_shared_cores_match_the_canonical_sources():
    shared = PROJECT.parent / "shared"
    for vendored, canonical in (
        ("hooks/_csp_core.py", "csp_core.py"),
        ("hooks/_import_core.py", "import_core.py"),
    ):
        assert (PROJECT / vendored).read_bytes() == (shared / canonical).read_bytes(), (
            f"{vendored} drifted from consumer-examples/shared/{canonical}; "
            "run python3 tls-edge/tools/sync_consumer_shared.py"
        )
