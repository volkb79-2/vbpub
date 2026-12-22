"""The documented first-release sequence runs on a clean host, in order.

``docs/BOOTSTRAP-FROM-ZERO.md`` is executable here: its fenced command blocks
are extracted and run against a throw-away tree with a fake Docker. The oracle
is that step 1 reaches a working first ``cmru`` invocation from the artifacts
the build actually produced (no preinstalled CMRU, no stale wheel), and that a
stale tester-image pin cannot silently keep the old cli-extended bytes.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import tomllib
import zipfile
from pathlib import Path

import pytest

from cmru.release_preconditions import bootstrap_run_gate_version_error
from tests.test_installed_wheel_subprocess import (
    CX_LIB,
    PROJECT_DIR,
    REPO_ROOT,
    _bootstrap_tree,
    _with_source_library,
)

GUIDE = REPO_ROOT / "docs" / "BOOTSTRAP-FROM-ZERO.md"
IDENTITY_TOOL = PROJECT_DIR / "tools" / "cli_extended_release_identity.py"
DOCKERFILE = REPO_ROOT / "tester-unified" / "Dockerfile"

RUN_GATE_VERSION_SEQUENCE = r'''RUN_GATE_VERSION="$(
  git describe --tags --abbrev=0 --match 'run-gate-v*' 2>/dev/null ||
    awk -F'[][]' '/^## \[[0-9]+\.[0-9]+\.[0-9]+\] - / { print $2; exit }' \
      run-gate-project/CHANGES.md
)"
RUN_GATE_VERSION="${RUN_GATE_VERSION#run-gate-v}"
if [[ ! "$RUN_GATE_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Run-Gate version must come from a run-gate-v* tag or a stable run-gate-project/CHANGES.md heading; got '$RUN_GATE_VERSION'" >&2
  exit 2
fi
export RUN_GATE_VERSION'''

_needs_repo = pytest.mark.skipif(
    not (GUIDE.is_file() and CX_LIB.is_dir()),
    reason="repository-root guide/library absent (isolated mutation fixture)",
)


def _step_blocks(step: int) -> list[str]:
    """The fenced ``bash`` blocks of one numbered step of the guide."""
    text = GUIDE.read_text(encoding="utf-8")
    start = re.search(rf"^{step}\. \*\*", text, re.MULTILINE)
    following = re.search(rf"^{step + 1}\. \*\*", text, re.MULTILINE)
    assert start and following, f"guide step {step} not found"
    section = text[start.start():following.start()]
    blocks = re.findall(r"```bash\n(.*?)```", section, re.DOTALL)
    return [re.sub(r"^   ", "", block, flags=re.MULTILINE) for block in blocks]


def _toy_cmru_wheel(directory: Path, version: str, marker: str) -> Path:
    """A minimal real wheel carrying a ``cmru`` console script."""
    directory.mkdir(parents=True, exist_ok=True)
    dist_info = f"cmru-{version}.dist-info"
    wheel = directory / f"cmru-{version}-py3-none-any.whl"
    files = {
        "cmru_toy.py": (
            "def main():\n"
            "    import cli_extended  # the wheel installed beside it\n"
            f"    print({marker!r})\n"
        ),
        f"{dist_info}/METADATA": f"Metadata-Version: 2.1\nName: cmru\nVersion: {version}\n",
        f"{dist_info}/WHEEL": "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        f"{dist_info}/entry_points.txt": "[console_scripts]\ncmru = cmru_toy:main\n",
    }
    record = "".join(f"{name},,\n" for name in files) + f"{dist_info}/RECORD,,\n"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        archive.writestr(f"{dist_info}/RECORD", record)
    return wheel


def _read_env_file(path: Path) -> dict[str, str]:
    out = subprocess.run(
        ["bash", "-c", 'set -a; . "$1"; env -0', "_", str(path)],
        capture_output=True, text=True, check=True, env={"PATH": "/usr/bin:/bin"},
    ).stdout
    return dict(item.split("=", 1) for item in out.split("\0") if "=" in item)


@_needs_repo
def test_step_one_reaches_a_working_first_cmru_from_the_artifacts_it_built(tmp_path):
    tree = _bootstrap_tree(tmp_path)
    _with_source_library(tree)
    root: Path = tree["repo_root"]  # type: ignore[assignment]
    env: dict[str, str] = tree["env"]  # type: ignore[assignment]

    # A genuinely clean host: neither a cmru command nor a cmru distribution is
    # visible, and the only environment is a fresh venv without system packages.
    clean_path = f"{Path(env['PATH'].split(':')[0])}:/usr/bin:/bin"
    assert shutil.which("cmru", path=clean_path) is None
    venv = tmp_path / "estate-venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True)
    estate_python = venv / "bin" / "python"
    # A STALE cmru from an earlier life of this environment must be replaced, not kept.
    stale = _toy_cmru_wheel(tmp_path / "stale", "9.9.9", "stale-cmru")
    subprocess.run(
        [str(estate_python), "-m", "pip", "install", "--no-index", "--no-deps", str(stale)],
        check=True, capture_output=True,
    )
    toy = _toy_cmru_wheel(tmp_path / "toy", "0.0.0+bootstrap.source", "bootstrapped-cmru")
    env.update(
        PATH=clean_path,
        ESTATE_PYTHON=str(estate_python),
        CMRU_TEST_TOY_CMRU_WHEEL=str(toy),
    )

    blocks = _step_blocks(1)
    assert len(blocks) == 1
    script = "set -euo pipefail\n" + blocks[0]
    # Every command in the block precedes the first cmru invocation or is it.
    assert script.index("pip install") < script.index("cmru --version")
    result = subprocess.run(
        ["bash", "-c", script], cwd=root, env=env, capture_output=True, text=True, check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "bootstrapped-cmru"
    # The wheels installed are exactly the ones the build recorded, by path and digest.
    identity = _read_env_file(root / "cmru" / "dist" / "bootstrap-artifacts.env")
    cmru_wheel = Path(identity["BOOTSTRAP_CMRU_WHEEL"])
    cx_wheel = Path(identity["BOOTSTRAP_CLI_EXTENDED_WHEEL"])
    assert cmru_wheel.parent == root / "cmru" / "dist" and cmru_wheel.name == toy.name
    assert hashlib.sha256(cmru_wheel.read_bytes()).hexdigest() == identity["BOOTSTRAP_CMRU_WHEEL_SHA256"]
    assert hashlib.sha256(cx_wheel.read_bytes()).hexdigest() == identity["BOOTSTRAP_CLI_EXTENDED_WHEEL_SHA256"]
    installed = subprocess.run(
        [str(estate_python), "-c",
         "import importlib.metadata as m; print(m.version('cli-extended'), m.version('cmru'))"],
        capture_output=True, text=True, check=True,
        cwd=tmp_path,  # never the project dir: its local cmru.egg-info would shadow the venv's dist
    ).stdout.split()
    assert installed == ["0.8.0+bootstrap.source", "0.0.0+bootstrap.source"]  # stale 9.9.9 replaced


@_needs_repo
def test_step_one_install_refuses_a_wheel_that_changed_after_the_build(tmp_path):
    tree = _bootstrap_tree(tmp_path)
    _with_source_library(tree)
    root: Path = tree["repo_root"]  # type: ignore[assignment]
    env: dict[str, str] = tree["env"]  # type: ignore[assignment]
    toy = _toy_cmru_wheel(tmp_path / "toy", "0.0.0+bootstrap.source", "bootstrapped-cmru")
    venv = tmp_path / "estate-venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True)
    env.update(
        PATH=f"{env['PATH'].split(':')[0]}:/usr/bin:/bin",
        ESTATE_PYTHON=str(venv / "bin" / "python"), CMRU_TEST_TOY_CMRU_WHEEL=str(toy),
    )
    build_only, _, rest = _step_blocks(1)[0].partition("\n. cmru/dist/bootstrap-artifacts.env")
    subprocess.run(["bash", "-c", "set -e\n" + build_only], cwd=root, env=env, check=True, capture_output=True)
    wheel = next((root / "cmru" / "dist").glob("cmru-*.whl"))
    wheel.write_bytes(wheel.read_bytes() + b"tampered")

    result = subprocess.run(
        ["bash", "-c", "set -euo pipefail\n. cmru/dist/bootstrap-artifacts.env" + rest],
        cwd=root, env=env, capture_output=True, text=True, check=False,
    )

    assert result.returncode != 0
    assert "FAILED" in result.stdout or "FAILED" in result.stderr
    assert not (venv / "bin" / "cmru").exists()


# --- the released cli-extended bytes reach the tester image ---

OLD_PIN_SHA = "a" * 64
NEW_SHA = "b" * 64
OLD_URL = "https://github.com/volkb79-2/vbpub/releases/download/cli-extended-v0.3.0/cli_extended-0.3.0-py3-none-any.whl"


def _dockerfile(path: Path, url: str, sha: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "FROM scratch\n"
        "ARG CLI_EXTENDED_RESOLVE=pinned\n"
        f"ARG CLI_EXTENDED_WHEEL_URL={url}\n"
        f"ARG CLI_EXTENDED_WHEEL_SHA256={sha}\n",
        encoding="utf-8",
    )


def _pointer(path: Path, sha: str, url: str) -> None:
    # The pointer's version must name the wheel version in the URL (the real
    # Dockerfile pin moves with every cli-extended release); 0.3.0 otherwise.
    named = re.search(r"cli_extended-(\d+\.\d+\.\d+)-", url)
    version = named.group(1) if named else "0.3.0"
    path.write_text(json.dumps({"version": version, "asset": "x.whl", "sha256": sha, "url": url}), encoding="utf-8")


def _identity(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(IDENTITY_TOOL), *args], capture_output=True, text=True, check=False,
    )


def _parse(output: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in output.splitlines())


def test_newly_released_bytes_that_differ_from_the_old_pin_select_latest(tmp_path):
    _dockerfile(tmp_path / "Dockerfile", OLD_URL, OLD_PIN_SHA)
    _pointer(tmp_path / "latest.json", NEW_SHA, OLD_URL)

    result = _identity(
        "--released-sha256", NEW_SHA, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    )

    assert result.returncode == 0, result.stderr
    values = _parse(result.stdout)
    assert values["CLI_EXTENDED_DOCKERFILE_PIN"] == "stale"
    assert values["CLI_EXTENDED_RESOLVE"] == "latest"  # never the old embedded digest
    assert values["CLI_EXTENDED_RELEASED_SHA256"] == NEW_SHA
    assert values["CLI_EXTENDED_DOCKERFILE_PIN_SHA256"] == OLD_PIN_SHA


def test_a_pin_updated_to_the_released_asset_may_use_pinned(tmp_path):
    _dockerfile(tmp_path / "Dockerfile", OLD_URL, NEW_SHA)
    _pointer(tmp_path / "latest.json", NEW_SHA, OLD_URL)

    result = _identity(
        "--released-sha256", NEW_SHA, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    )

    values = _parse(result.stdout)
    assert (values["CLI_EXTENDED_DOCKERFILE_PIN"], values["CLI_EXTENDED_RESOLVE"]) == ("current", "pinned")


def test_same_digest_but_a_different_url_is_not_a_current_pin(tmp_path):
    _dockerfile(tmp_path / "Dockerfile", OLD_URL.replace("v0.3.0", "v0.2.0"), NEW_SHA)
    _pointer(tmp_path / "latest.json", NEW_SHA, OLD_URL)

    values = _parse(_identity(
        "--released-sha256", NEW_SHA, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    ).stdout)

    assert values["CLI_EXTENDED_RESOLVE"] == "latest"


@pytest.mark.parametrize("released", ["", "ABC", "B" * 64])
def test_a_malformed_released_digest_refuses(tmp_path, released):
    _dockerfile(tmp_path / "Dockerfile", OLD_URL, OLD_PIN_SHA)
    _pointer(tmp_path / "latest.json", NEW_SHA, OLD_URL)

    result = _identity(
        "--released-sha256", released, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    )

    assert result.returncode == 2 and result.stdout == ""
    assert "64 lowercase hex" in result.stderr


def test_a_pointer_that_does_not_name_the_published_digest_refuses(tmp_path):
    _dockerfile(tmp_path / "Dockerfile", OLD_URL, OLD_PIN_SHA)
    _pointer(tmp_path / "latest.json", OLD_PIN_SHA, OLD_URL)  # still the old release

    result = _identity(
        "--released-sha256", NEW_SHA, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    )

    assert result.returncode == 2 and result.stdout == ""
    assert OLD_PIN_SHA in result.stderr and NEW_SHA in result.stderr


@pytest.mark.parametrize("content", [None, "not json", "[]", json.dumps({"version": "1"})])
def test_an_unreadable_or_malformed_pointer_is_a_refusal_not_no_release(tmp_path, content):
    _dockerfile(tmp_path / "Dockerfile", OLD_URL, OLD_PIN_SHA)
    if content is not None:
        (tmp_path / "latest.json").write_text(content, encoding="utf-8")

    result = _identity(
        "--released-sha256", NEW_SHA, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    )

    assert result.returncode == 2 and result.stdout == ""
    assert result.stderr.startswith("cli-extended-release-identity:")


@pytest.mark.parametrize(("version", "url"), [
    ("1; touch PWNED", OLD_URL),
    ("0.3.0", OLD_URL.replace("cli_extended-0.3.0", "cli_extended-0.3.0$(touch PWNED)")),
    ("0.3.0", OLD_URL.replace("cli-extended-v0.3.0/", "cli-extended-v0.3.0/../../x/")),
    ("0.3.0", OLD_URL.replace("cli-extended-v0.3.0", "cli-extended-v0.4.0")),
    ("0.4.0", OLD_URL),
    (None, OLD_URL),
], ids=["version-command", "url-command", "url-traversal", "tag-mismatch", "version-mismatch", "no-version"])
def test_a_hostile_or_inconsistent_pointer_is_refused_before_anything_reaches_eval(
    tmp_path, version, url,
):
    """The guide `eval`s this output, so a replaced pointer must never inject shell."""
    _dockerfile(tmp_path / "Dockerfile", OLD_URL, OLD_PIN_SHA)
    document = {"asset": "x.whl", "sha256": NEW_SHA, "url": url}
    if version is not None:
        document["version"] = version
    (tmp_path / "latest.json").write_text(json.dumps(document), encoding="utf-8")

    result = _identity(
        "--released-sha256", NEW_SHA, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    )

    assert result.returncode == 2, result.stdout
    assert result.stdout == ""
    assert "cli-extended-release-identity:" in result.stderr


def test_the_identity_output_is_safe_to_eval(tmp_path):
    _dockerfile(tmp_path / "Dockerfile", OLD_URL, OLD_PIN_SHA)
    _pointer(tmp_path / "latest.json", NEW_SHA, OLD_URL)
    result = _identity(
        "--released-sha256", NEW_SHA, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    )
    assert result.returncode == 0, result.stderr

    evaluated = subprocess.run(
        ["bash", "-c", 'eval "$1"; printf "%s\\n" "$CLI_EXTENDED_RELEASED_URL" "$CLI_EXTENDED_RESOLVE"', "_", result.stdout],
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert evaluated == [OLD_URL, "latest"]


def test_a_malformed_dockerfile_pin_is_refused(tmp_path):
    _dockerfile(tmp_path / "Dockerfile", OLD_URL, "a$(id)b")
    _pointer(tmp_path / "latest.json", NEW_SHA, OLD_URL)
    result = _identity(
        "--released-sha256", NEW_SHA, "--dockerfile", str(tmp_path / "Dockerfile"),
        "--pointer-file", str(tmp_path / "latest.json"),
    )
    assert result.returncode == 2
    assert "pinned CLI_EXTENDED_WHEEL_SHA256" in result.stderr


@pytest.mark.skipif(not DOCKERFILE.is_file(), reason="tester-unified absent (isolated mutation fixture)")
def test_the_real_dockerfile_pin_is_readable_by_the_check(tmp_path):
    text = DOCKERFILE.read_text(encoding="utf-8")
    pinned = re.search(r"^ARG CLI_EXTENDED_WHEEL_SHA256=([0-9a-f]{64})$", text, re.MULTILINE).group(1)
    url = re.search(r"^ARG CLI_EXTENDED_WHEEL_URL=(\S+)$", text, re.MULTILINE).group(1)
    # The subject is READABILITY, not a frozen version: the ARGs must parse out and drive the
    # pinned decision. It froze `v0.8.0` and broke the moment the pin moved to 0.8.1 (994acf836),
    # which no lane collected because this file is not in `full-tests`. The shape asserted here
    # is what the identity check consumes: a release-download URL whose file name is derived
    # from the version segment (no hardcoded patch level, so the next pin bump cannot repeat it).
    match = re.fullmatch(
        r"https://github\.com/[^/]+/[^/]+/releases/download/"
        r"cli-extended-v([0-9]+(?:\.[0-9]+)*)/cli_extended-([0-9]+(?:\.[0-9]+)*)-py3-none-any\.whl",
        url,
    )
    assert match is not None, f"unexpected CLI_EXTENDED_WHEEL_URL shape: {url!r}"
    assert match.group(1) == match.group(2), f"tag and asset versions disagree in {url!r}"
    _pointer(tmp_path / "latest.json", pinned, url)

    values = _parse(_identity(
        "--released-sha256", pinned, "--dockerfile", str(DOCKERFILE),
        "--pointer-file", str(tmp_path / "latest.json"),
    ).stdout)

    assert values["CLI_EXTENDED_RESOLVE"] == "pinned"


def _step_three_tree(tmp_path: Path, pin_sha: str, pointer_sha: str) -> tuple[Path, dict[str, str], Path]:
    """A tree where ``build-image.sh`` and ``docker`` are recorders."""
    root = tmp_path / "tree"
    (root / "cmru" / "tools").mkdir(parents=True)
    shutil.copy2(IDENTITY_TOOL, root / "cmru" / "tools" / IDENTITY_TOOL.name)
    _dockerfile(root / "tester-unified" / "Dockerfile", OLD_URL, pin_sha)
    _pointer(root / "latest.json", pointer_sha, OLD_URL)
    log = tmp_path / "build.log"
    builder = root / "tester-unified" / "build-image.sh"
    builder.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\n', encoding="utf-8")
    builder.chmod(0o755)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    docker = fake_bin / "docker"
    docker.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        '  *org.vbpub.cli-extended.wheel-sha256*) echo "$FAKE_CLI_EXTENDED_LABEL";;\n'
        '  *) echo "sha256:image-$$";;\n'
        "esac\n",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {
        "PATH": f"{fake_bin}:{os.environ['PATH']}", "HOME": str(tmp_path),
        # What the (fake) built image's cli-extended label says it installed.
        "FAKE_CLI_EXTENDED_LABEL": NEW_SHA,
    }
    return root, env, log


def _release_log(released: str) -> str:
    """What `cmru release cli-extended` leaves in the root audit log (quiet push step)."""
    return (
        "[INFO] CLI-EXTENDED_WHEEL_ASSET_URL=https://example.invalid/cli_extended-0.3.0-py3-none-any.whl\n"
        f"[INFO] CLI-EXTENDED_WHEEL_SHA256={released}\n"
        f"[INFO] CLI-EXTENDED_WHEEL_SHA256_URL=https://example.invalid/{released}.sha256\n"
    )


def _run_step_three_identity_block(
    root: Path, env: dict[str, str], released: str, log_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run step 3's identity block with the digest READ from the release log, as documented."""
    blocks = _step_blocks(3)
    block = next(item for item in blocks if "cli_extended_release_identity.py" in item)
    needle = "--dockerfile tester-unified/Dockerfile"
    assert block.count(needle) == 2  # the pre-build check and the post-build re-check
    block = block.replace(needle, needle + " --pointer-file latest.json")
    # The digest is never typed: no placeholder is left for the operator to fill in.
    assert re.search(r"<[^>\n]+>", block) is None, block
    assert "CLI_EXTENDED_RELEASED_SHA256='" not in block
    (root / "cmru.release.log").write_text(
        _release_log(released) if log_text is None else log_text, encoding="utf-8",
    )
    return subprocess.run(
        ["bash", "-c", "set -euo pipefail\n" + block], cwd=root, env=env,
        capture_output=True, text=True, check=False,
    )


@_needs_repo
def test_step_three_rebuilds_the_image_from_the_released_bytes_when_the_pin_is_stale(tmp_path):
    root, env, log = _step_three_tree(tmp_path, pin_sha=OLD_PIN_SHA, pointer_sha=NEW_SHA)

    result = _run_step_three_identity_block(root, env, NEW_SHA)

    assert result.returncode == 0, result.stderr
    (command,) = log.read_text(encoding="utf-8").splitlines()
    assert "--cli-extended-resolve latest" in command and "--no-cache" in command
    # `latest` is only ever built with the published digest, never unverified.
    assert f"--cli-extended-wheel-sha256 {NEW_SHA}" in command
    assert "--cli-extended-resolve pinned" not in command
    assert "--tag tester-unified:cli-extended-released" in command
    assert "Dockerfile pin: stale; resolve mode: latest" in result.stdout


@_needs_repo
def test_step_three_never_builds_when_the_pointer_lags_the_published_release(tmp_path):
    root, env, log = _step_three_tree(tmp_path, pin_sha=OLD_PIN_SHA, pointer_sha=OLD_PIN_SHA)

    result = _run_step_three_identity_block(root, env, NEW_SHA)

    assert result.returncode == 2
    assert not log.exists()  # build-image.sh was never reached


@_needs_repo
def test_step_three_refuses_an_image_whose_label_names_other_bytes(tmp_path):
    root, env, log = _step_three_tree(tmp_path, pin_sha=OLD_PIN_SHA, pointer_sha=NEW_SHA)
    env["FAKE_CLI_EXTENDED_LABEL"] = OLD_PIN_SHA  # the image kept the old pinned bytes

    result = _run_step_three_identity_block(root, env, NEW_SHA)

    assert result.returncode != 0
    assert "tester-unified:cli-extended-released" in log.read_text(encoding="utf-8")  # built, then refused


@_needs_repo
def test_step_three_pinned_mode_passes_no_digest_flag_when_the_pin_is_current(tmp_path):
    root, env, log = _step_three_tree(tmp_path, pin_sha=NEW_SHA, pointer_sha=NEW_SHA)

    result = _run_step_three_identity_block(root, env, NEW_SHA)

    assert result.returncode == 0, result.stderr
    (command,) = log.read_text(encoding="utf-8").splitlines()
    assert "--cli-extended-resolve pinned" in command
    assert "--cli-extended-wheel-sha256" not in command


@_needs_repo
def test_every_run_gate_tester_input_the_guide_passes_is_read_by_run_gate_source():
    """A `RUN_GATE_TESTER_*` value the guide exports must reach real Run-Gate code.

    Run-Gate ignores an unknown environment variable, so a guide that names an
    input no Run-Gate source reads is a pasteable step that cannot fail. The
    consumer is Run-Gate 24.0.1's ``tools/release_candidate.py``; the step-4
    tests below also prove each value is one that consumer accepts.
    """
    text = GUIDE.read_text(encoding="utf-8")
    named = set(re.findall(r"\b(RUN_GATE_TESTER_[A-Z0-9_]+)=", text))
    assert named, "the guide passes no RUN_GATE_TESTER_* input; update this oracle"
    sources = [
        path for path in (REPO_ROOT / "run-gate-project").rglob("*.py")
        if "tests" not in path.relative_to(REPO_ROOT / "run-gate-project").parts
    ]
    # Count a name only where code can read it: a quoted string literal, not a comment.
    read = {
        name for name in named
        if any(
            re.search(rf"""(["']){name}\1""", path.read_text(encoding="utf-8", errors="replace"))
            for path in sources
        )
    }
    # The guide pins each release's image through the environment the root
    # `tester-unified` declares as `image_env`; the CGProfile and Run-Gate gate
    # lanes run there, so a CMRU-only `cmru-mutation` declaration does not count.
    root_config = REPO_ROOT / "run-gate.root.toml"
    assert root_config.is_file(), "the estate root Run-Gate config is missing"
    root = tomllib.loads(root_config.read_text(encoding="utf-8"))
    image_env = root.get("environments", {}).get("tester-unified", {}).get("image_env")
    if isinstance(image_env, str):
        read.add(image_env)
    assert named <= read, (
        "the from-zero guide passes Run-Gate inputs that no Run-Gate source reads: "
        + ", ".join(sorted(named - read))
    )


@_needs_repo
def test_the_guide_names_the_log_interface_and_the_exact_cgroup_inputs():
    text = GUIDE.read_text(encoding="utf-8")
    flat = " ".join(text.split())
    # step 3 reads the published identity from the release log, not the terminal
    assert "cmru.release.log" in text and "grep -E 'CLI-EXTENDED_WHEEL_(SHA256|ASSET_URL)=' cmru.release.log" in text
    assert 'while IFS= read -r release_log_line' in text
    assert "`quiet = true`" in text
    # wheel-build does not read the bootstrap-only variable
    assert "does **not** read `CMRU_BOOTSTRAP_CGROUP_PARENT`" in flat
    assert "`CMRU_DOCKER_CGROUP_PARENT` or `$CGROUP_PARENT_DEV_BACKGROUND`" in flat
    # each release command pins its own image
    cgprofile = next(
        block for block in _step_blocks(4) if "cmru release cgprofile" in block
    )
    assert "RUN_GATE_TESTER_UNIFIED_IMAGE=" in cgprofile.split("cmru release cgprofile")[0]
    assert "RUN_GATE_TESTER_CLI_EXTENDED_SHA256=" in cgprofile


@_needs_repo
def test_guide_rejects_empty_and_garbage_release_digests(tmp_path):
    step_three = next(
        block for block in _step_blocks(3) if "released_digests=()" in block
    )
    start = step_three.index("released_digests=()")
    end = step_three.index("unset CLI_EXTENDED_RESOLVE", start)
    validation = step_three[start:end] + '\necho "digest accepted"\n'

    cases = (
        ("a" * 64, 0),
        ("", 2),
        ("z" * 64, 2),
    )
    for digest, expected_status in cases:
        (tmp_path / "cmru.release.log").write_text(
            f"[INFO] CLI-EXTENDED_WHEEL_SHA256={digest}\n", encoding="utf-8",
        )
        result = subprocess.run(
            ["bash", "-c", validation],
            cwd=tmp_path,
            capture_output=True,
            text=True,
        )
        assert result.returncode == expected_status, result.stderr
        if expected_status:
            assert "64-character lowercase SHA-256 digest" in result.stderr


@_needs_repo
def test_guide_wheel_lookup_does_not_use_process_substitution():
    assert all("< <(" not in block for block in _step_blocks(4))


# --- step 4: the guide's tester inputs are exactly what Run-Gate's release tooling accepts ---

UPSTREAM_BASE = "mcr.microsoft.com/devcontainers/python:3.14-trixie"
RELEASE_CANDIDATE = REPO_ROOT / "run-gate-project" / "tools" / "release_candidate.py"
STEP_FOUR_IMAGE = "sha256:" + "e" * 64
TESTER_INPUTS = (
    "RUN_GATE_TESTER_UNIFIED_IMAGE", "RUN_GATE_TESTER_UNIFIED_BASE_IMAGE",
    "RUN_GATE_TESTER_CLI_EXTENDED_RESOLVE", "RUN_GATE_TESTER_CLI_EXTENDED_SHA256",
)

_needs_run_gate_tools = pytest.mark.skipif(
    not (GUIDE.is_file() and RELEASE_CANDIDATE.is_file()),
    reason="repository-root guide or Run-Gate release tooling absent (isolated mutation fixture)",
)


def _run_gate_release_candidate():
    """Run-Gate's own release tooling from this checkout: the real consumer."""
    spec = importlib.util.spec_from_file_location(
        "_run_gate_release_candidate_for_cmru_guide", RELEASE_CANDIDATE,
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_step_four(tmp_path: Path, **variables: str) -> tuple[subprocess.CompletedProcess[str], list[dict]]:
    """Run step 4's release block with a recording ``cmru`` and a fixed image ID."""
    (block,) = [item for item in _step_blocks(4) if "cmru release run-gate-project" in item]
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    calls = tmp_path / "cmru.calls"
    (fake_bin / "cmru").write_text(
        "#!/bin/sh\n"
        'printf "CALL %s\\n" "$*" >> "$CMRU_CALLS"\n'
        'env | grep "^RUN_GATE_TESTER_" | sort >> "$CMRU_CALLS"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    (fake_bin / "docker").write_text(f'#!/bin/sh\necho "{STEP_FOUR_IMAGE}"\n', encoding="utf-8")
    for name in ("cmru", "docker"):
        (fake_bin / name).chmod(0o755)
    # A clean environment: no ambient RUN_GATE_TESTER_* value can reach a release.
    env = {
        "PATH": f"{fake_bin}:/usr/bin:/bin", "HOME": str(tmp_path),
        "CMRU_CALLS": str(calls), "RUN_GATE_VERSION": "25.4.0", **variables,
    }
    result = subprocess.run(
        ["bash", "-c", "set -euo pipefail\n" + block], cwd=tmp_path, env=env,
        capture_output=True, text=True, check=False,
    )
    records: list[dict] = []
    for line in calls.read_text(encoding="utf-8").splitlines() if calls.exists() else ():
        if line.startswith("CALL "):
            records.append({"argv": line[len("CALL "):], "env": {}})
        else:
            name, _, value = line.partition("=")
            records[-1]["env"][name] = value
    return result, records


@_needs_run_gate_tools
@pytest.mark.parametrize("resolve", ["pinned", "latest"])
def test_step_four_gives_run_gate_exactly_the_tester_inputs_its_release_tooling_accepts(
    tmp_path, monkeypatch, resolve,
):
    result, calls = _run_step_four(
        tmp_path, CLI_EXTENDED_RESOLVE=resolve, CLI_EXTENDED_RELEASED_SHA256=NEW_SHA,
    )

    assert result.returncode == 0, result.stderr
    cgprofile, run_gate = calls
    # CGProfile's release builds no tester image: it gets the image and nothing that
    # would be silently ignored.
    assert cgprofile["argv"] == "release cgprofile --set-version 1.0.0"
    assert cgprofile["env"] == {"RUN_GATE_TESTER_UNIFIED_IMAGE": STEP_FOUR_IMAGE}
    assert run_gate["argv"].startswith("release run-gate-project --set-version ")
    expected = {
        "RUN_GATE_TESTER_UNIFIED_BASE_IMAGE": UPSTREAM_BASE,
        "RUN_GATE_TESTER_CLI_EXTENDED_RESOLVE": resolve,
    }
    if resolve == "latest":
        expected["RUN_GATE_TESTER_CLI_EXTENDED_SHA256"] = NEW_SHA
    assert run_gate["env"] == expected

    # The real Run-Gate consumer accepts exactly these values and builds from them.
    release_candidate = _run_gate_release_candidate()
    for name in TESTER_INPUTS:
        monkeypatch.delenv(name, raising=False)
    for name, value in run_gate["env"].items():
        monkeypatch.setenv(name, value)
    options = release_candidate._tester_image_options()
    assert options == (UPSTREAM_BASE, resolve, NEW_SHA if resolve == "latest" else "")
    command = release_candidate._tester_image_build_command("tester-unified:guide", options)
    assert command[command.index("--base-image") + 1] == UPSTREAM_BASE
    assert command[command.index("--cli-extended-resolve") + 1] == resolve
    assert release_candidate._expected_base_image(command) == UPSTREAM_BASE
    if resolve == "latest":
        assert command[command.index("--cli-extended-wheel-sha256") + 1] == NEW_SHA
        assert release_candidate._expected_cli_extended_sha256(command) == NEW_SHA
    else:
        assert "--cli-extended-wheel-sha256" not in command
        # pinned: the image must carry the Dockerfile's own pinned wheel digest
        pin = re.search(r"^ARG CLI_EXTENDED_WHEEL_SHA256=([0-9a-f]{64})$", DOCKERFILE.read_text("utf-8"), re.MULTILINE)
        assert release_candidate._expected_cli_extended_sha256(command) == pin.group(1)


@_needs_run_gate_tools
def test_run_gate_refuses_a_digest_outside_latest_so_the_guide_must_not_pass_one(monkeypatch):
    """Control: the oracle above can go red. Run-Gate refuses the published digest with
    `pinned`, which the identity check reports once the Dockerfile pin is current."""
    release_candidate = _run_gate_release_candidate()
    for name in TESTER_INPUTS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RUN_GATE_TESTER_UNIFIED_BASE_IMAGE", UPSTREAM_BASE)
    monkeypatch.setenv("RUN_GATE_TESTER_CLI_EXTENDED_RESOLVE", "pinned")
    monkeypatch.setenv("RUN_GATE_TESTER_CLI_EXTENDED_SHA256", NEW_SHA)

    with pytest.raises(release_candidate.ReleaseCandidateError, match="valid only with"):
        release_candidate._tester_image_options()


@_needs_run_gate_tools
@pytest.mark.parametrize("variables", [
    {},
    {"CLI_EXTENDED_RESOLVE": "latest"},
], ids=["no-step-three-mode", "latest-without-the-published-digest"])
def test_step_four_never_starts_the_run_gate_release_without_its_step_three_inputs(tmp_path, variables):
    result, calls = _run_step_four(tmp_path, **variables)

    assert result.returncode != 0
    assert not any(call["argv"].startswith("release run-gate-project") for call in calls)


@_needs_repo
def test_one_upstream_base_is_named_for_every_zero_release_tester_image():
    commands = "\n".join(_bash_blocks())
    named = re.findall(r"--base-image (\S+)", commands)
    named += re.findall(r"RUN_GATE_TESTER_UNIFIED_BASE_IMAGE=(\S+)", commands)
    # step 2's bootstrap image, step 3's and step 4's rebuilds, and Run-Gate's own rebuild
    assert len(named) >= 4 and set(named) == {UPSTREAM_BASE}, named
    # ... and it is not the Dockerfile's default, so the base label tells them apart.
    if DOCKERFILE.is_file():
        default = re.search(
            r"^ARG TESTER_UNIFIED_BASE_IMAGE=(\S+)$", DOCKERFILE.read_text("utf-8"), re.MULTILINE,
        ).group(1)
        assert default != UPSTREAM_BASE


@_needs_repo
@pytest.mark.parametrize(
    "log_text",
    [
        "",
        "[INFO] nothing about cli-extended here\n",
        f"[INFO] CLI-EXTENDED_WHEEL_SHA256={NEW_SHA}\n[INFO] CLI-EXTENDED_WHEEL_SHA256={OLD_PIN_SHA}\n",
        "[INFO] CLI-EXTENDED_WHEEL_SHA256=" + "B" * 64 + "\n",
    ],
    ids=["empty-log", "no-identity-line", "two-different-digests", "not-lowercase-hex"],
)
def test_step_three_refuses_a_release_log_that_does_not_name_exactly_one_digest(tmp_path, log_text):
    root, env, log = _step_three_tree(tmp_path, pin_sha=OLD_PIN_SHA, pointer_sha=NEW_SHA)

    result = _run_step_three_identity_block(root, env, NEW_SHA, log_text=log_text)

    assert result.returncode != 0
    assert not log.exists()  # the image build was never reached with a guessed digest


# --- the guide itself is a contract: fences, ordering, versions and the first cmru command ---

def _fenced(text: str) -> list[tuple[str, str]]:
    """Every fenced block as ``(info string, dedented body)``, in document order."""
    return [
        (info, textwrap.dedent(body))
        for info, body in re.findall(r"^[ ]*```(\S*)\n(.*?)^[ ]*```[ ]*$", text, re.DOTALL | re.MULTILINE)
    ]


def _bash_blocks() -> list[str]:
    return [body for info, body in _fenced(GUIDE.read_text(encoding="utf-8")) if info == "bash"]


@_needs_repo
def test_every_fence_of_the_guide_is_closed_and_every_shell_block_parses():
    text = GUIDE.read_text(encoding="utf-8")
    fence_lines = [line for line in text.splitlines() if line.strip().startswith("```")]
    assert len(fence_lines) % 2 == 0, "an unclosed or stray code fence"
    assert len(fence_lines) == 2 * len(_fenced(text))
    blocks = _bash_blocks()
    assert len(blocks) >= 8  # a fence regex that silently finds nothing must not pass
    for block in blocks:
        parsed = subprocess.run(["bash", "-n"], input=block, capture_output=True, text=True, check=False)
        assert parsed.returncode == 0, f"{parsed.stderr}\n{block}"


@_needs_repo
def test_no_shell_block_has_a_doubled_dangling_or_placeholder_line():
    for block in _bash_blocks():
        lines = block.splitlines()
        for number, line in enumerate(lines):
            # A doubled backslash ends the command instead of continuing it (the next line then
            # runs as a separate, failing command).
            assert not re.search(r"\\\\\s*$", line), line
            if line.rstrip().endswith("\\"):
                assert number + 1 < len(lines) and lines[number + 1].strip(), f"dangling continuation: {line}"
        # An operator-fill-in marker such as <value from the log> is not pasteable.
        assert not re.search(r"<[A-Za-z][^<>\n]* [^<>\n]*>", block), block


@_needs_repo
def test_the_tester_resource_inputs_reach_every_tester_image_build():
    """build-image.sh starts with the tester-gate host-slice preflight, which reads these
    values only from the environment. An inline prefix on one build leaves every later
    build (steps 3 and 4) refusing for missing configuration, so they must be exported
    before the first block that builds an image."""
    earlier = _text_before_first_image_build(_bash_blocks())
    for key in (
        "CMRU_TESTER_MEMORY", "CMRU_TESTER_MEMORY_SWAP", "CMRU_TESTER_CPUS",
        "CMRU_TESTER_PIDS_LIMIT", "CMRU_TESTER_CGROUP_PROBE_IMAGE",
    ):
        assert re.search(rf"^export (?:\S+ )*{key}=", earlier, re.MULTILINE), key


def _text_before_first_image_build(blocks: list[str]) -> str:
    """Every guide line before the first line that INVOKES tester-unified/build-image.sh.

    The earlier form took the first BLOCK that merely mentioned the script, so a comment in the
    block that also holds the exports made `earlier` empty and the oracle fail on a correct guide
    (the 6.2.0 candidate's false-positive bootstrap oracle). Comment lines never count as an
    invocation, and the lines of the same block above the invocation do count as earlier.
    """
    lines = [line for block in blocks for line in block.splitlines()]
    first = next(
        i for i, line in enumerate(lines)
        if "tester-unified/build-image.sh" in line and not line.lstrip().startswith("#")
    )
    return "\n".join(lines[:first])


def test_the_build_order_oracle_ignores_comment_mentions_and_counts_same_block_exports():
    comment_first = ["# run tester-unified/build-image.sh later\nexport CMRU_TESTER_MEMORY=1g\ntester-unified/build-image.sh"]
    assert "export CMRU_TESTER_MEMORY=1g" in _text_before_first_image_build(comment_first)
    exports_after = ["tester-unified/build-image.sh --tag x\nexport CMRU_TESTER_MEMORY=1g"]
    assert "CMRU_TESTER_MEMORY" not in _text_before_first_image_build(exports_after)


@_needs_repo
def test_the_controller_is_installed_and_on_path_before_the_first_cmru_command():
    commands: list[str] = []
    for block in _bash_blocks():
        commands.extend(block.splitlines())
    first_cmru = next(i for i, line in enumerate(commands) if re.search(r"(?<![\w./-])cmru\s", line))
    install = next(i for i, line in enumerate(commands) if "pip install --no-index" in line)
    # The first build script prints install commands only; the guide runs them itself, and
    # puts the environment that now owns `cmru` first on PATH AFTER installing and before use.
    path_after_install = [
        i for i, line in enumerate(commands) if line.startswith("export PATH=") and install < i < first_cmru
    ]
    assert install < first_cmru and path_after_install
    assert commands[first_cmru].strip() == "cmru --version"
    assert "bootstrap-artifacts.env" in "\n".join(commands[:install])


@_needs_repo
def test_bootstrap_documents_one_run_gate_version_derivation_and_no_literal_pins():
    text = GUIDE.read_text(encoding="utf-8")
    matching = [
        block for block in _bash_blocks() if RUN_GATE_VERSION_SEQUENCE in block
    ]

    assert len(matching) == 1
    assert "\n".join(matching).count("git describe --tags --abbrev=0 --match 'run-gate-v*'") == 1
    assert not re.search(
        r"SETUPTOOLS_SCM_PRETEND_VERSION_FOR_RUN_GATE=(?:\")?[0-9]+\.[0-9]+\.[0-9]+",
        text,
    )
    assert not re.search(r"run_gate-[0-9]+\.[0-9]+\.[0-9]+-", text)
    assert not re.search(
        r"cmru release run-gate-project --set-version (?:\")?[0-9]+\.[0-9]+\.[0-9]+",
        text,
    )


def _run_gate_version_repo(tmp_path: Path, changes_version: str) -> Path:
    repo = tmp_path / "repo"
    (repo / "run-gate-project").mkdir(parents=True)
    (repo / "run-gate-project" / "CHANGES.md").write_text(
        "# Changelog — Run-Gate\n\n"
        "## [Unreleased]\n\n<!-- cmru: release history -->\n\n"
        f"## [{changes_version}] - 2026-11-08\n\n"
        "## [0.9.0] - 2026-11-07\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "config", "user.email", "test@cmru.test"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "CMRU test"], cwd=repo, check=True)
    subprocess.run(["git", "add", "run-gate-project/CHANGES.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=repo, check=True)
    return repo


def _documented_run_gate_version_sequence() -> str:
    block = next(block for block in _bash_blocks() if "git describe --tags --abbrev=0" in block)
    start = block.index('RUN_GATE_VERSION="$(')
    end = block.index("export RUN_GATE_VERSION", start) + len("export RUN_GATE_VERSION")
    return block[start:end]


@pytest.mark.parametrize(
    ("tag", "changes_version", "expected"),
    [
        (None, "25.4.0", "25.4.0"),
        ("run-gate-v25.3.0", "25.4.0", "25.3.0"),
    ],
    ids=["from-zero-changes-fallback", "existing-tag-wins"],
)
def test_the_documented_derivation_works_with_and_without_a_run_gate_tag(
    tmp_path, tag, changes_version, expected,
):
    repo = _run_gate_version_repo(tmp_path, changes_version)
    if tag is not None:
        subprocess.run(["git", "tag", tag], cwd=repo, check=True)

    sequence = _documented_run_gate_version_sequence()
    result = subprocess.run(
        ["bash", "-c", "set -euo pipefail\n" + sequence + '\nprintf "%s\\n" "$RUN_GATE_VERSION"'],
        cwd=repo, capture_output=True, text=True, check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == expected


@pytest.mark.parametrize(
    ("tag", "changes_version"),
    [
        (None, "Unreleased"),
        ("run-gate-v25.4.0-rc1", "25.4.0"),
    ],
    ids=["no-tag-or-stable-heading", "non-stable-tag"],
)
def test_the_documented_derivation_refuses_when_it_cannot_read_a_stable_version(
    tmp_path, tag, changes_version,
):
    repo = _run_gate_version_repo(tmp_path, changes_version)
    if tag is not None:
        subprocess.run(["git", "tag", tag], cwd=repo, check=True)
    else:
        (repo / "run-gate-project" / "CHANGES.md").write_text(
            "## [Unreleased]\n\n<!-- cmru: release history -->\n",
            encoding="utf-8",
        )

    sequence = _documented_run_gate_version_sequence()
    result = subprocess.run(
        ["bash", "-c", "set -euo pipefail\n" + sequence],
        cwd=repo, capture_output=True, text=True, check=False,
    )

    assert result.returncode == 2
    assert "must come from a run-gate-v* tag or a stable" in result.stderr


def _fake_docker_path(tmp_path: Path) -> tuple[str, Path]:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    log = tmp_path / "docker.log"
    docker = fake_bin / "docker"
    docker.write_text(f'#!/bin/sh\necho "docker $*" >> "{log}"\n', encoding="utf-8")
    docker.chmod(0o755)
    return f"{fake_bin}:/usr/bin:/bin", log


@_needs_repo
@pytest.mark.parametrize("missing", [None, "CGROUP_PARENT_DEV_BACKGROUND", "CGROUP_PARENT_DEV_GATES", "ESTATE_PYTHON"])
def test_the_setup_block_derives_the_checkout_and_refuses_before_pulling_when_an_input_is_missing(
    tmp_path, missing,
):
    setup = next(block for block in _bash_blocks() if "git rev-parse --show-toplevel" in block)
    assert setup.index("docker pull") > setup.index("ESTATE_PYTHON")  # nothing is pulled before the checks
    repo = tmp_path / "checkout"
    (repo / "docs").mkdir(parents=True)
    (repo / "run-gate-project").mkdir()
    (repo / "run-gate-project" / "CHANGES.md").write_text(
        "## [Unreleased]\n\n<!-- cmru: release history -->\n\n"
        "## [25.4.0] - 2026-11-08\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    python = tmp_path / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\n", encoding="utf-8")
    python.chmod(0o755)
    path, log = _fake_docker_path(tmp_path)
    env = {
        "PATH": path, "HOME": str(tmp_path), "ESTATE_PYTHON": str(python),
        "CGROUP_PARENT_DEV_BACKGROUND": "background.slice", "CGROUP_PARENT_DEV_GATES": "gates.slice",
    }
    if missing:
        env.pop(missing)

    result = subprocess.run(
        ["bash", "-c", "set -euo pipefail\n" + setup + '\nprintf "%s\\n" "$PWD" "$PATH"\n'],
        cwd=repo / "docs", env=env, capture_output=True, text=True, check=False,
    )

    if missing:
        assert result.returncode != 0 and missing in result.stderr
        assert not log.exists()  # no Docker call with an unproven environment
    else:
        assert result.returncode == 0, result.stderr
        pwd, new_path = result.stdout.splitlines()[-2:]
        assert Path(pwd).resolve() == repo.resolve()  # the root is derived from git, from a subdirectory
        assert new_path.split(":")[0] == str(python.parent)
        assert "docker pull debian@sha256:" in log.read_text(encoding="utf-8")


@_needs_repo
def test_the_release_commands_follow_the_declared_graph_and_one_set_of_versions():
    releases: list[tuple[str, str]] = []
    for block in _bash_blocks():
        releases += re.findall(r"cmru release (\S+) --set-version (\S+)", block)
    order = [project for project, _ in releases]
    versions = dict(releases)
    assert order == ["cli-extended", "cgprofile", "run-gate-project", "cmru"]
    declared = tomllib.loads((REPO_ROOT / "cmru.orchestration.toml").read_text(encoding="utf-8"))
    for index, project in enumerate(order):
        providers = declared["orchestration"]["project"][project]["depends_on"]
        # Every declared provider that the guide releases is released before its consumer ...
        assert all(order.index(provider) < index for provider in providers if provider in order), project
    # ... and CMRU's own providers (runtime wheel and gate Run-Gate) are both released first.
    assert set(declared["orchestration"]["project"]["cmru"]["depends_on"]) <= set(order[:-1])
    # The first cli-extended version must satisfy CMRU's declared floor, which the prose names.
    pyproject = (PROJECT_DIR / "pyproject.toml").read_text(encoding="utf-8")
    floor = re.search(r'"cli-extended>=([0-9][0-9.]*)"', pyproject).group(1)
    assert tuple(map(int, versions["cli-extended"].split("."))) >= tuple(map(int, floor.split(".")))
    assert f"`cli-extended>={floor}`" in GUIDE.read_text(encoding="utf-8")
    # Run-Gate has one derivation and every release use names that variable.
    text = GUIDE.read_text(encoding="utf-8")
    assert versions["run-gate-project"] == '"$RUN_GATE_VERSION"'
    for fragment in (
        "`$RUN_GATE_VERSION`;",
        'SETUPTOOLS_SCM_PRETEND_VERSION_FOR_RUN_GATE="$RUN_GATE_VERSION"',
        'run_gate-"$RUN_GATE_VERSION"-*.whl',
        '--set-version "$RUN_GATE_VERSION"',
        '*/dist/run_gate-$RUN_GATE_VERSION-*.whl',
        "retained Run-Gate $RUN_GATE_VERSION wheel",
    ):
        assert fragment in text, fragment
    assert bootstrap_run_gate_version_error(text) is None
