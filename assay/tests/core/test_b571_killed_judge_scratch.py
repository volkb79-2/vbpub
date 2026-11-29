"""A killed judge's scratch directory is swept; a live one survives (B571).

Never run outside a gate lane: this test starts two children and kills one of
them. It signals only the two ``Popen`` handles it started itself, by their own
process ids -- never a pattern, a group or a negative pid.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path

from assay import scratch_dirs

#: Each child mirrors what a judge does: record its lane budget, create one
#: owned directory with a marker and a file, print the name, then wait.
_CHILD = """
import sys
import tempfile
from pathlib import Path

import assay.scratch_dirs as scratch_dirs

scratch_dirs._LANE_BUDGET.set(None)
tempfile.tempdir = sys.argv[1]
scratch_dirs.judge_start(0.2)
owned = scratch_dirs.OwnedTemporaryDirectory("assay-p23-")
payload = Path(owned.name) / "payload.txt"
payload.write_text("p23\\n", encoding="utf-8")
print(owned.name, flush=True)
sys.stdin.read()
"""

_SCRATCH_PARENT = str(Path(scratch_dirs.__file__).resolve().parents[1])


def _start(root: Path) -> subprocess.Popen[str]:
    environment = {"PYTHONPATH": _SCRATCH_PARENT}
    return subprocess.Popen(
        [sys.executable, "-c", _CHILD, str(root)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=environment,
    )


def _directory_of(child: subprocess.Popen[str], root: Path) -> Path:
    line = child.stdout.readline().strip()
    assert line, f"the child printed no directory: {child.stderr.read()}"
    directory = Path(line)
    assert directory.parent == root
    assert directory.name.startswith("assay-p23-")
    return directory


def test_a_killed_judges_directory_is_swept_while_the_live_one_survives(
    tmp_path, monkeypatch
):
    root = tmp_path / "shared-root"
    root.mkdir()
    killed = _start(root)
    live = _start(root)
    try:
        killed_directory = _directory_of(killed, root)
        live_directory = _directory_of(live, root)
        assert killed_directory != live_directory
        for directory in (killed_directory, live_directory):
            assert (directory / scratch_dirs.MARKER_NAME).is_file()
            assert (directory / "payload.txt").is_file()

        killed.kill()
        killed.wait()

        # The budget the children recorded is beaten by real elapsed time,
        # never by a lock that the live child no longer holds.
        time.sleep(0.5)
        monkeypatch.setattr(tempfile, "tempdir", str(root))
        scratch_dirs.judge_start(0.2)

        assert not killed_directory.exists()
        assert live_directory.is_dir()
        assert (live_directory / "payload.txt").is_file()
        assert (live_directory / scratch_dirs.MARKER_NAME).is_file()
    finally:
        if live.stdin is not None:
            live.stdin.close()
        try:
            live.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            live.kill()
            live.wait()
