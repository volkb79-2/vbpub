"""KI-250: the cli-extended wheel the build installs comes from the RESOLVED record.

Before this, the pin had exactly one home: the text of
`ARG CLI_EXTENDED_WHEEL_SHA256=` inside the Dockerfile, read back with `sed`. A
newly resolved release therefore reached the image only after a Dockerfile edit,
and an image built from an older pin went unreported. The block below is the
build's own pin decision, exercised directly so "the record decides the build
args" is a checked fact rather than a reading of the script.
"""
from __future__ import annotations

import importlib.util
import re
import shlex
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "build-image.sh"
RECORDED_SHA256 = "47ee68abf26ba418dde8122db9a87dc1ed1a3e318128c27b75de903f6b51353f"
RECORDED_URL = (
    "https://github.com/volkb79-2/vbpub/releases/download/cli-extended-v0.8.1/"
    "cli_extended-0.8.1-py3-none-any.whl"
)
LABEL = "org.vbpub.cli-extended.wheel-sha256"
NEWER_SHA256 = "a" * 64
NEWER_URL = (
    "https://github.com/volkb79-2/vbpub/releases/download/cli-extended-v0.9.0/"
    "cli_extended-0.9.0-py3-none-any.whl"
)


def _pin_block() -> str:
    script = SCRIPT.read_text(encoding="utf-8")
    start = script.index("# >>> cli-extended pin block")
    end = script.index("# <<< cli-extended pin block")
    return script[start:end]


def _record(*, sha256: str = RECORDED_SHA256, url: str = RECORDED_URL) -> str:
    version = "0.8.1" if sha256 == RECORDED_SHA256 else "0.9.0"
    asset = url.rsplit("/", 1)[-1]
    return f'''[versions.targets."github-release.cli-extended"]
mode = "single"
constraint = ">=0.8.0,<0.9.0"

[versions.targets."github-release.cli-extended".github-release]
repository = "volkb79-2/vbpub"
release_tag = "cli-extended-v{{version}}"
asset = "cli_extended-{{version}}-py3-none-any.whl"
internal = true
label = "{LABEL}"

[versions.targets."github-release.cli-extended".resolved]
version = "{version}"
resolved_at = "2026-12-22T15:17:55Z"
age_cutoff = "2026-12-22T15:17:55Z"
age_window_days = 0
internal = true
resolved_regime = "released"

[versions.targets."github-release.cli-extended".resolved.sources.github-release]
version = "{version}"
released_at = "2026-12-18T20:44:10Z"
age_source = "github-release-published-at"
tag = "cli-extended-v{version}"
asset = "{asset}"
url = "{url}"
sha256 = "{sha256}"
'''


def _pin(
    tmp_path: Path, *, dockerfile_sha256: str = RECORDED_SHA256,
    record: str | None = None, resolve: str = "", sha256: str = "",
) -> tuple[subprocess.CompletedProcess, Path]:
    project = tmp_path / "tester-unified"
    project.mkdir(parents=True, exist_ok=True)
    dockerfile = project / "Dockerfile"
    dockerfile.write_text(
        f"ARG CLI_EXTENDED_WHEEL_SHA256={dockerfile_sha256}\n", encoding="utf-8",
    )
    if record is not None:
        (project / "cmru.toml").write_text(record, encoding="utf-8")
    script = "\n".join((
        "set -uo pipefail",
        f"repo_root={shlex.quote(str(tmp_path))}",
        f"cli_extended_resolve={shlex.quote(resolve)}",
        f"cli_extended_sha256={shlex.quote(sha256)}",
        _pin_block(),
        "cli_extended_pin",
        'printf "rc=%s\\n" "$?"',
    ))
    completed = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=False,
    )
    return completed, dockerfile


def _args(stdout: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in stdout.splitlines():
        if line.startswith("--build-arg "):
            name, _, value = line.removeprefix("--build-arg ").partition("=")
            values[name] = value
        elif line.startswith("EXPECTED_SHA256="):
            values["EXPECTED_SHA256"] = line.split("=", 1)[1]
    return values


def test_the_resolved_record_decides_the_build_arguments(tmp_path):
    """The Dockerfile's ARG text disagrees; the record wins."""
    completed, dockerfile = _pin(
        tmp_path,
        dockerfile_sha256=RECORDED_SHA256,
        record=_record(sha256=NEWER_SHA256, url=NEWER_URL),
    )
    assert completed.returncode == 0, completed.stderr
    values = _args(completed.stdout)
    assert values["CLI_EXTENDED_RESOLVE"] == "pinned"
    assert values["CLI_EXTENDED_WHEEL_URL"] == NEWER_URL
    assert values["CLI_EXTENDED_WHEEL_SHA256"] == NEWER_SHA256
    assert values["EXPECTED_SHA256"] == NEWER_SHA256
    # No Dockerfile edit was needed to reach the new release, and none happened.
    assert RECORDED_SHA256 in dockerfile.read_text(encoding="utf-8")
    assert "cli-extended from the resolved record: 0.9.0" in completed.stderr


def test_a_newly_resolved_release_moves_the_arguments_with_no_dockerfile_edit(tmp_path):
    """Two resolves, one untouched Dockerfile: the args follow the record both times."""
    first, _dockerfile = _pin(tmp_path / "a", record=_record())
    second, _same = _pin(tmp_path / "b", record=_record(sha256=NEWER_SHA256, url=NEWER_URL))
    assert first.returncode == second.returncode == 0
    assert _args(first.stdout)["CLI_EXTENDED_WHEEL_SHA256"] == RECORDED_SHA256
    assert _args(second.stdout)["CLI_EXTENDED_WHEEL_SHA256"] == NEWER_SHA256
    assert _args(first.stdout)["CLI_EXTENDED_WHEEL_URL"] == RECORDED_URL
    assert _args(second.stdout)["CLI_EXTENDED_WHEEL_URL"] == NEWER_URL


def test_without_a_record_the_dockerfile_arg_is_still_the_pin(tmp_path):
    completed, _dockerfile = _pin(tmp_path, dockerfile_sha256=RECORDED_SHA256, record=None)
    assert completed.returncode == 0, completed.stderr
    values = _args(completed.stdout)
    assert values["EXPECTED_SHA256"] == RECORDED_SHA256
    # Nothing overrides the wheel on the fallback path: the Dockerfile defaults stand.
    assert "CLI_EXTENDED_WHEEL_URL" not in values
    assert "no resolved cli-extended record" in completed.stderr

    completed, _dockerfile = _pin(
        tmp_path / "pinned", record=None, resolve="pinned",
    )
    assert completed.returncode == 0, completed.stderr
    assert _args(completed.stdout)["CLI_EXTENDED_RESOLVE"] == "pinned"


def test_a_malformed_record_is_refused_instead_of_falling_back(tmp_path):
    completed, _dockerfile = _pin(
        tmp_path, record=_record().replace(RECORDED_SHA256, "not-a-digest"),
    )
    assert completed.returncode == 0, completed.stderr  # bash exited 0; the PIN function said 2
    assert "rc=2" in completed.stdout
    assert "EXPECTED_SHA256" not in completed.stdout
    assert "records no sha256" in completed.stderr


def test_the_explicit_digest_and_the_other_modes_keep_their_own_contract(tmp_path):
    completed, _dockerfile = _pin(tmp_path, record=_record(), sha256=NEWER_SHA256)
    assert "rc=2" in completed.stdout
    assert "valid only with --cli-extended-resolve local or latest" in completed.stderr

    completed, _dockerfile = _pin(tmp_path / "latest", resolve="latest", record=_record())
    assert "rc=2" in completed.stdout
    assert "requires --cli-extended-wheel-sha256" in completed.stderr

    completed, _dockerfile = _pin(
        tmp_path / "local", resolve="local", record=_record(), sha256=NEWER_SHA256,
    )
    values = _args(completed.stdout)
    assert "rc=0" in completed.stdout
    assert values["CLI_EXTENDED_RESOLVE"] == "local"
    assert values["CLI_EXTENDED_WHEEL_SHA256"] == NEWER_SHA256
    # A local build installs its own wheel, so it never takes the record's URL.
    assert "CLI_EXTENDED_WHEEL_URL" not in values


def test_the_committed_record_is_a_verifiable_release_pin():
    config = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))
    target = config["versions"]["targets"]["github-release.cli-extended"]
    source = target["github-release"]
    assert source["internal"] is True
    assert source["label"] == LABEL
    assert "age_window_days" not in target, "the zero window is derived from internal = true"
    record = target["resolved"]
    assert record["age_window_days"] == 0
    assert record["internal"] is True
    assert record["resolved_regime"] == "released"
    recorded = record["sources"]["github-release"]
    assert re.fullmatch(r"[0-9a-f]{64}", recorded["sha256"])
    assert recorded["tag"] == f"cli-extended-v{recorded['version']}"
    assert recorded["asset"] == f"cli_extended-{recorded['version']}-py3-none-any.whl"
    assert recorded["url"] == (
        f"https://github.com/volkb79-2/vbpub/releases/download/"
        f"{recorded['tag']}/{recorded['asset']}"
    )


def _load_release_image():
    spec = importlib.util.spec_from_file_location(
        "tester_unified_release_image_pin", ROOT / "scripts" / "release_image.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_a_release_build_leaves_the_pin_to_build_image_and_its_record(tmp_path):
    """`cmru release` passes no cli-extended override, so the record path is the release path."""
    module = _load_release_image()
    calls = []

    def runner(argv, **_kwargs):
        calls.append(list(argv))
        if argv[:3] == ["git", "rev-parse", "HEAD"]:
            return "a" * 40
        if argv[:3] == ["docker", "image", "inspect"]:
            return "sha256:" + "b" * 64
        return ""

    module.build(runner=runner, path=tmp_path / "tested-image.json")
    build_call = next(call for call in calls if call[0].endswith("build-image.sh"))
    assert not [argument for argument in build_call if "cli-extended" in argument]


def test_every_declared_github_release_target_declares_what_drift_compares():
    """A release target that can never be checked is not a pin, it is a hope."""
    listing = subprocess.run(
        ["git", "-C", str(ROOT.parent), "ls-files", "*cmru.toml"],
        capture_output=True, text=True, check=False,
    )
    assert listing.returncode == 0, listing.stderr
    checked = 0
    relative_paths = listing.stdout.splitlines() + ["cmru.orchestration.toml"]
    for relative in relative_paths:
        path = ROOT.parent / relative
        if not path.is_file():
            continue
        document = tomllib.loads(path.read_text(encoding="utf-8"))
        for target_id, target in document.get("versions", {}).get("targets", {}).items():
            source = target.get("github-release") if isinstance(target, dict) else None
            if not isinstance(source, dict):
                continue
            checked += 1
            assert source.get("internal") is True, f"{relative}: {target_id} must be an own-tools target"
            assert source.get("label"), (
                f"{relative}: {target_id} declares no label, so `cmru versions drift` has nothing "
                "to compare an image against"
            )
            recorded = target.get("resolved", {}).get("sources", {}).get("github-release")
            assert isinstance(recorded, dict), (
                f"{relative}: {target_id} has no resolved record; run `cmru versions resolve`"
            )
            assert re.fullmatch(r"[0-9a-f]{64}", str(recorded.get("sha256")))
    assert checked, "no github-release target is declared anywhere in this repository"
