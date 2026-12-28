"""The cockpit rollout installer's tag grammar and dry-run flow (CTL-158).

`cmru`'s internal `after_build` install stages the retained wheel under
`<name>-v<version>`, and a setuptools-scm internal build version carries a PEP 440
dev segment and local label (e.g. `0.1.dev19893+gd627d9315`). The installer used to
accept only `X.Y.Z`, so a dev build could never be rolled out. These tests pin both
the accepted grammar and that the derived wheel name and download URL stay exact.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "scripts/rollout-cockpit-tools.sh"
VENV_LINE = "venv_prefix=/opt/mdt/venv\n"
WHEEL_BYTES = b"wheel-bytes"


def _staged(tmp_path: Path):
    """Copy the installer with a fixture venv prefix (the same rewrite cmru does)."""
    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    python = venv / "bin/python"
    python.write_text('#!/usr/bin/env bash\n[ "$1" = "-" ] && { echo ""; exit 0; }\necho 1.0.0\n')
    python.chmod(0o755)
    source = INSTALLER.read_text(encoding="utf-8")
    assert source.count(VENV_LINE) == 1
    script = tmp_path / "rollout-cockpit-tools.sh"
    script.write_text(source.replace(VENV_LINE, f"venv_prefix={venv}\n"), encoding="utf-8")
    script.chmod(0o755)
    return script


def _fake_curl(tmp_path: Path) -> tuple[str, Path]:
    """A curl that records its argv and serves `WHEEL_BYTES` plus a matching sidecar."""
    log = tmp_path / "curl.log"
    digest = hashlib.sha256(WHEEL_BYTES).hexdigest()
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    curl = tools / "curl"
    curl.write_text(
        "#!/usr/bin/env bash\n"
        f"printf '%s\\n' \"$*\" >> {log}\n"
        "out=\n"
        "while [ $# -gt 0 ]; do [ \"$1\" = -o ] && { out=$2; shift; }; shift; done\n"
        f"case \"$out\" in *.sha256) printf '%s  x\\n' {digest} > \"$out\" ;; "
        "*) printf 'wheel-bytes' > \"$out\" ;; esac\n"
    )
    curl.chmod(0o755)
    return f"{tools}{os.pathsep}{os.environ['PATH']}", log


@pytest.mark.parametrize("tag", [
    "demo-v1.2.3;touch /tmp/x",
    "demo-v1.2.3/../x",
    "demo-v1.2.3+gd627d9315-dirty",
    "demo-v1",
    "Demo-v1.2.3",
])
def test_tag_validation_rejects_non_version_shapes(tmp_path: Path, tag: str):
    script = _staged(tmp_path)
    result = subprocess.run(
        [str(script), "--dry-run", "--tag", tag],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 3
    assert "bad tag" in result.stderr


@pytest.mark.parametrize("tag,whl", [
    ("agctl-v0.1.dev19893+gd627d9315", "agctl-0.1.dev19893+gd627d9315-py3-none-any.whl"),
    ("cli-extended-v1.0.0rc1+build.5", "cli_extended-1.0.0rc1+build.5-py3-none-any.whl"),
    ("demo-v1.2.3", "demo-1.2.3-py3-none-any.whl"),
])
def test_dev_and_release_tags_dry_run_with_exact_wheel_url(tmp_path: Path, tag: str, whl: str):
    script = _staged(tmp_path)
    path, log = _fake_curl(tmp_path)
    result = subprocess.run(
        [str(script), "--dry-run", "--tag", tag],
        capture_output=True, text=True, check=False, env={**os.environ, "PATH": path},
    )
    assert result.returncode == 0, result.stderr
    assert "DRY RUN: would pip install" in result.stdout
    urls = log.read_text().splitlines()
    base = "https://github.com/volkb79-2/vbpub/releases/download"
    assert any(u.endswith(f" {base}/{tag}/{whl}") for u in urls)
    assert any(u.endswith(f" {base}/{tag}/{whl}.sha256") for u in urls)
