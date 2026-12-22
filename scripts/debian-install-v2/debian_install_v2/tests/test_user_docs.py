from __future__ import annotations

import json
import re
from dataclasses import fields
from pathlib import Path
from urllib.parse import unquote, urlsplit

from debian_install_v2 import layout_policy
from debian_install_v2.config import (
    BTRFS_SCHEMA_VERSION,
    CLOUD_INIT_CLEANUP_MODES,
    SCHEMA_VERSION,
    SUPPORTED_SCHEMA_VERSIONS,
    Config,
    load_config,
)
from debian_install_v2.customscript import build_customscript_bundle
from debian_install_v2.profiles import list_builtin_profiles, load_builtin_profile


PROJECT = Path(__file__).resolve().parents[2]
DOCS = {
    PROJECT / "README.md",
    PROJECT / "docs" / "DESIGN-GUIDE.md",
    PROJECT / "docs" / "CONSUMERS.md",
}
LINK_DOCS = DOCS | {
    PROJECT / "testing" / "vm" / "README.md",
    PROJECT / "testing" / "vm" / "USAGE-TESTING.md",
}
CONFIG_KEYS = {item.name for item in fields(Config)}


def _markdown_config_examples(path: Path):
    text = path.read_text(encoding="utf-8")
    for match in re.finditer(
        r"(?ms)^```(?P<language>json)[^\n]*\n(?P<body>.*?)^```",
        text,
    ):
        value = json.loads(match.group("body"))
        if isinstance(value, dict) and CONFIG_KEYS.intersection(value):
            yield value

    for match in re.finditer(r"--config-json\s*\\\s*'([^']*)'", text, re.S):
        yield json.loads(match.group(1))


def test_all_documented_config_examples_use_the_current_loader_and_schema():
    count = 0
    for path in DOCS:
        for example in _markdown_config_examples(path):
            count += 1
            assert example.get("schema_version") in SUPPORTED_SCHEMA_VERSIONS, path
            load_config(raw_json=json.dumps(example))
    assert count >= 2


def test_partitioning_is_adoptable_from_user_documents():
    for path in (PROJECT / "README.md", PROJECT / "docs" / "CONSUMERS.md", PROJECT / "docs" / "DESIGN-GUIDE.md"):
        text = path.read_text(encoding="utf-8")
        assert "partitioning" in text, path
        for removed in ("root_max_size_gb", "disk_layout", "data_area"):
            for example in _markdown_config_examples(path):
                assert removed not in example, (path, removed)
    assert any(
        example.get("partitioning") for path in DOCS for example in _markdown_config_examples(path)
    )


def test_each_user_doc_explains_one_plan_and_the_temporary_swap_span():
    for path in DOCS:
        text = re.sub(r"\s+", " ", path.read_text(encoding="utf-8").lower())
        assert "swap_policy" in text and "partitioning" in text, path
        assert "vbpub-swap-span" in text, path
        assert "swap_policy" in text and "off" in text and "on" in text, path


def test_each_user_doc_explains_journal_visibility_during_data_mount():
    for path in DOCS:
        text = path.read_text(encoding="utf-8").lower()
        assert "install-time journal" in text, path
        assert "hidden" in text and "/var/log/journal" in text, path
        assert "journalctl --flush" in text, path
        assert "not verified" in text or "unverified" in text, path
        assert "systemd-journald" in text, path


def test_readme_keeps_the_plain_defaults_next_to_the_partitioning_layout():
    examples = list(_markdown_config_examples(PROJECT / "README.md"))
    assert any(
        example.get("swap_disk_total_gb", "missing") is None and not example.get("partitioning")
        for example in examples
    )
    assert any(example.get("partitioning") for example in examples)


def test_every_cloud_init_cleanup_mode_is_named_in_user_docs():
    text = "\n".join(path.read_text(encoding="utf-8") for path in DOCS)
    for mode in CLOUD_INIT_CLEANUP_MODES:
        assert f"`{mode}`" in text


def test_every_user_doc_states_that_root_and_swap_are_one_plan():
    text = "\n".join(path.read_text(encoding="utf-8") for path in DOCS)
    assert "`swap_policy`" in text
    assert "root" in text and "partitioning" in text
    for value in ('"keep"', '"*"', "on", "off"):
        assert f"`{value}`" in text


def test_each_user_doc_discloses_that_managed_swap_takes_over_guest_swap_state():
    for path in DOCS:
        text = path.read_text(encoding="utf-8").lower()
        assert re.search(r"all (?:currently )?active swap", text), path
        assert "logical volume" in text or "logical-volume" in text, path
        assert re.search(r"removes\s+configured\s+swapfiles", text), path
        assert re.search(
            r"(?:retained pre-root swap partition|pre-root swap partition.{0,100}retained)",
            text,
            re.S,
        ), path


def test_swap_size_formula_and_pre_root_count_are_documented_for_consumers():
    consumers = (PROJECT / "docs" / "CONSUMERS.md").read_text(encoding="utf-8")
    assert "RAM × 2" in consumers
    assert "20% of disk capacity" in consumers
    assert re.search(r"counts\s+toward both the requested total size", consumers)
    assert "default total count of four" in consumers


def test_each_user_doc_says_root_shrink_safety_precedes_swapfile_cleanup():
    for path in DOCS:
        text = path.read_text(encoding="utf-8").lower()
        assert "root-shrink safety is checked before swapfile cleanup" in text, path


def test_released_profile_files_parse_with_loader_and_are_named_in_user_docs():
    text = "\n".join(path.read_text(encoding="utf-8") for path in DOCS)
    for profile_id in list_builtin_profiles():
        profile = load_builtin_profile(profile_id)
        assert profile.get("schema_version") == SCHEMA_VERSION
        load_config(raw_json=json.dumps(profile))
        assert f"`{profile_id}`" in text


EXAMPLES = PROJECT / "examples"


def test_committed_examples_load_and_a_btrfs_root_one_is_carried():
    """An ISO-installed btrfs root needs schema 2, which no shipped profile is.

    The released profiles are deliberately schema 1 (they keep their legacy ext4
    meaning) and a btrfs root REFUSES schema 1 by name, so without a committed
    example the only correct shape lived in a fenced Markdown block that no
    tooling can consume and no run can be driven from. This pins that one.
    """
    files = sorted(EXAMPLES.glob("*.json"))
    assert files, f"no committed example configs under {EXAMPLES}"
    btrfs_root = 0
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        config = load_config(raw_json=json.dumps(data))
        is_iso_btrfs = config.schema_version == BTRFS_SCHEMA_VERSION and path.name.startswith("iso-btrfs")
        # root_fs is only named for the example that IS a btrfs root. Asserting
        # the btrfs contract for every file would refuse a future, legitimate
        # schema-1 ext4 example with btrfs_config_requires_schema_version_2 —
        # the test would pin this file instead of the rule it documents.
        layout_policy.disk_spec(
            data["partitioning"],
            root_fs="btrfs" if is_iso_btrfs else None,
            schema_version=config.schema_version,
            swap_policy=config.swap_policy,
            swap_partition_count=config.swap_partition_count,
            run_io_benchmark=config.run_io_benchmark,
        )
        if is_iso_btrfs:
            btrfs_root += 1
            # `root: "*"` is what makes this the ISO-installed mode. The rollback
            # installer leaves the disk tail free on purpose so v2 can grow the
            # root into it (`poc/install-btrfs.sh:29`), and `_root_policy` derives
            # "resize" from anything but `keep`. A FIXED root size is the shape
            # this must exclude: disk_spec ACCEPTS `root: 40` on btrfs (a btrfs
            # root "owns the same disk plan as ext4"), and v2 would then grow the
            # ISO's root to 40 GiB, consuming the tail the data and swap
            # partitions are supposed to get. `keep` is also rejected by design:
            # it would leave the tail unused, defeating the reservation.
            # `reserve_gb` is NOT asserted: a reserve is legitimately accepted on
            # btrfs, so pinning its absence would pin this file rather than the
            # mode.
            assert data["partitioning"].get("root") == "*", path
            # The filename promises an `@cow` volume, so the file must carry one.
            # `data.kind: none` is a valid plan and would pass every check above,
            # leaving an example whose name claims something its body does not
            # describe.
            volumes = (data["partitioning"].get("data") or {}).get("volumes") or []
            assert data["partitioning"]["data"]["kind"] == "subvolumes", path
            assert any(v.get("name") == "@cow" and v.get("mount") == "/srv/cow" for v in volumes), path
            # An example that cannot produce a bundle is not runnable, which is
            # the whole point of committing one. `retain_controller_ssh_key: true`
            # without a key REFUSES outright (`customscript.py`), so the
            # documented placeholder route is the only one that works here.
            build_customscript_bundle(config, controller_ssh_placeholder=True)
    assert btrfs_root == 1, "exactly one ISO-btrfs example must be carried"


def _slug(heading: str) -> str:
    heading = re.sub(r"`([^`]*)`", r"\1", heading)
    heading = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", heading)
    heading = re.sub(r"<[^>]+>", "", heading).lower()
    heading = re.sub(r"[^a-z0-9 _-]", "", heading)
    return heading.strip().replace(" ", "-")


def _heading_slugs(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    return {
        _slug(match.group(1))
        for match in re.finditer(r"(?m)^#{1,6}\s+(.+?)\s*#*\s*$", text)
    }


def test_cross_document_heading_anchors_resolve():
    resolved_docs = {path.resolve() for path in LINK_DOCS}
    for source in LINK_DOCS:
        text = source.read_text(encoding="utf-8")
        for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
            target = match.group(1).split()[0].strip("<>")
            parsed = urlsplit(target)
            if parsed.scheme or not parsed.fragment:
                continue
            target_path = (
                (source.parent / unquote(parsed.path)).resolve()
                if parsed.path
                else source.resolve()
            )
            if target_path not in resolved_docs:
                continue
            assert unquote(parsed.fragment) in _heading_slugs(target_path), (
                source,
                target,
            )


def test_docs_name_the_surfaces_with_the_achieved_swap_figure_and_the_one_without():
    """The achieved figure's surfaces are pinned against `resolve_plan`'s real keys.

    README promised the achieved/requested pair "in `plan`'s output", but the
    offline `plan --disk-size` preview renders `plan_preview.resolve_plan`'s
    dict, which has no achieved figure at all (L1 review, run 7, item B). The
    offline resolver deliberately keeps its own contract -- it refuses a
    non-divisible layout rather than reporting a truncation -- so the docs must
    name the live surfaces and say plainly that the preview shows the requested
    total only. This test fails if either side drifts: a key quietly added to
    the preview, or the disclosure dropped from a user document.
    """
    from debian_install_v2.plan_preview import resolve_plan

    config = Config(
        partitioning={"root": 160, "data": {"kind": "partitions", "volumes": [
            {"size": "*", "fs": "btrfs", "mount": "/srv/cow", "label": "MDT_COW"},
        ]}},
        swap_policy="on",
        swap_disk_total_gb=16,
        swap_partition_count=3,
    )
    preview = resolve_plan(config, disk_size="512GiB")

    # The omission is a real one, not a vacuous one: this layout DOES truncate.
    table_swap_gib = sum(row["gib"] for row in preview["plan_table"] if row["entry"] == "swap")
    assert table_swap_gib < preview["swap_total_gib"]
    # ...and the preview still publishes only the requested figure.
    assert "swap_achieved_mib" not in preview
    assert preview["swap_total_gib"] == 16

    # Every user document discloses the exception beside the surfaces that do
    # carry the pair (the start report, the live `show_plan`/`plan` output and
    # the `swap_partitions` step detail).
    for path in DOCS:
        text = re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))
        assert re.search(r"offline `plan --disk-size` preview", text), path
        assert re.search(r"requested (total|target) only", text, re.I), path
        assert "swap_achieved_mib" in text, path
        for surface in ("start report", "swap_partitions", "show_plan"):
            assert surface in text, (path, surface)
