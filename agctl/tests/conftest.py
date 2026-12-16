"""Test services for agctl: an installed-distribution stand-in, and nothing else.

``agctl.cli.identity`` reads the installed ``agctl`` distribution and, by design, never invents
a literal version, so a source-mode gate run needs the same stand-in a real install provides.
This publishes a minimal ``.dist-info`` (the pattern fleetd's conftest established) instead of
weakening the refusal: a source tree that was never built or installed still refuses loudly.
"""

from __future__ import annotations

import atexit
import shutil
import sys
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pytest

WORKING_VERSION = "0.1.0"


def _publish_metadata() -> None:
    try:
        version("agctl")
    except PackageNotFoundError:
        pass
    else:
        return
    root = Path(tempfile.mkdtemp(prefix="agctl-test-dist-"))
    info = root / f"agctl-{WORKING_VERSION}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: agctl\nVersion: {WORKING_VERSION}\n", encoding="utf-8"
    )
    (info / "RECORD").write_text("", encoding="utf-8")
    sys.path.insert(0, str(root))
    atexit.register(shutil.rmtree, root, True)


_publish_metadata()


@pytest.fixture
def context_examples() -> Path:
    """The committed reference inputs used by the context model and CLI tests."""

    return Path(__file__).resolve().parents[1] / "examples" / "context"


@pytest.fixture(autouse=True)
def isolated_user_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Own `$HOME` so the live-config layer can never read the operator's real `~/.config/agctl/`.

    AGC-45 made `~/.config/agctl/` the FIRST layer a registry resolves from, so a test that left
    `$HOME` alone would silently read whatever that host's operator keeps there and the suite's
    result would depend on a file this repository does not own. `XDG_CONFIG_HOME` is cleared for
    the same reason: the derivation reads it first.
    """

    home = tmp_path / "user-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return home


@pytest.fixture
def isolated_controller_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep context CLI config reads inside the test's temporary tree."""

    home = tmp_path / "controller"
    home.mkdir()
    monkeypatch.setenv("CONTROLLER_HOME", str(home))
    monkeypatch.delenv("AGCTL_TOML", raising=False)
    return home
