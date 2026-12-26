"""DEC-022: an explicit install root (`--root PATH`) and a MOVABLE instance.

Every test runs the RENDERED get.py against fixture bundles/roots under ``tmp_path``:
no network and no real root (the harness patches ``geteuid`` to 0 for `as_root`).
The witnesses cover the contract: `--root` layout and precedence, the derived scope
(system for euid 0, user otherwise), relative/empty refusal, a root renamed on disk
(venv shebangs repaired, stubs relative, adapters asked to `apply`), and a stale
stub CONTENT at the same tag (pre-DEC-022 absolute stub) being rewritten by update.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from unittest import mock

import pytest

from tests.installer_fakes import (
    args, install, make_bundle, make_wheel, render_ns, rollback, sha, update, use_bundles,
)

V1, V2 = "demo-v1.0.0", "demo-v2.0.0"


def _exits(code):
    return pytest.raises(SystemExit, match=f"^{code}$")


def _wheel_project(tmp_path, **kw):
    """A project with one console script (`demotool`), launchers and a stable dir."""
    ns = render_ns(
        tmp_path, stable_dir="stack", stub_launchers=["demotool"], launchers=["demotool"],
        wheel_specs=[("vendor/demotool-*.whl", "demotool")], **kw,
    )
    use_bundles(ns, tmp_path / "b")
    return ns


def _release(tmp_path, tag, version, files=None):
    wheel = make_wheel(tmp_path / "w" / tag, "demotool", version, console="demotool")
    make_bundle(tmp_path / "b", tag,
                files={"README": f"readme {tag}\n".encode(), **(files or {})},
                wheels=[("demotool", wheel)])


def _record(root: Path) -> dict:
    path = root / "stack" / ".cmru-installer-sync.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _set_record_sha(root: Path, rel: str, digest: str) -> None:
    path = root / "stack" / ".cmru-installer-sync.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["files"][rel]["sha256"] = digest
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _run_tool(root: Path, name: str = "demotool"):
    env = {"PATH": os.environ.get("PATH", "")}
    return subprocess.run([str(root / "stack" / name)], capture_output=True, text=True, env=env)


# ─── --root resolution and precedence ────────────────────────────────────────


def test_resolve_root_defaults_and_precedence(tmp_path, monkeypatch):
    ns = render_ns(tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    resolve = ns["_resolve_root"]

    a = argparse.Namespace(scope=None, root=None)
    assert resolve(a) == ("system", Path(ns["INSTALL_DIR_SYSTEM"]))
    assert a.scope == "system" and a.root == Path(ns["INSTALL_DIR_SYSTEM"])

    b = argparse.Namespace(scope="user", root=None)
    assert resolve(b) == ("user", tmp_path / "xdg" / "demo")

    custom = tmp_path / "custom-root"
    with mock.patch.object(ns["os"], "geteuid", return_value=0):
        c = argparse.Namespace(scope=None, root=str(custom))
        assert resolve(c) == ("system", custom)
        assert c.scope == "system" and c.root == custom
        d = argparse.Namespace(scope="user", root=str(custom))
        assert resolve(d) == ("user", custom), "explicit --scope stays explicit for root"
    with mock.patch.object(ns["os"], "geteuid", return_value=1000):
        e = argparse.Namespace(scope=None, root=str(custom))
        assert resolve(e) == ("user", custom), "non-root --root derives user scope"


def test_root_expands_tilde_and_refuses_relative_or_empty(tmp_path, monkeypatch):
    ns = render_ns(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    with mock.patch.object(ns["os"], "geteuid", return_value=1000):
        a = argparse.Namespace(scope=None, root="~/instance")
        assert ns["_resolve_root"](a) == ("user", home / "instance")
        # `..` and `.` are normalised so get.py and the adapter resolve one root.
        b = argparse.Namespace(scope=None, root=str(tmp_path / "x" / ".." / "instance"))
        assert ns["_resolve_root"](b) == ("user", tmp_path / "instance")
        assert b.root == tmp_path / "instance"
        for bad in ("relative/root", "", "   "):
            c = argparse.Namespace(scope=None, root=bad)
            with _exits(2):
                ns["_resolve_root"](c)


def test_install_with_root_creates_only_that_root(tmp_path, capsys):
    ns = _wheel_project(tmp_path)
    _release(tmp_path, V1, "1.0.0")
    custom = tmp_path / "srv" / "custom-instance"
    custom.parent.mkdir()
    install(ns, version=V1, root=str(custom), scope=None)
    assert (custom / "state.json").is_file()
    assert (custom / "current").is_symlink()
    assert (custom / "stack" / "demotool").is_file()
    assert not Path(ns["INSTALL_DIR_SYSTEM"]).exists(), "the default root must stay untouched"
    assert _run_tool(custom).stdout.strip() == "demotool 1.0.0"
    out = capsys.readouterr().out
    assert f"root={custom}" in out and "scope=system" in out


def test_without_root_the_default_behaviour_is_unchanged(tmp_path):
    ns = _wheel_project(tmp_path)
    _release(tmp_path, V1, "1.0.0")
    install(ns, version=V1)
    root = Path(ns["INSTALL_DIR_SYSTEM"])
    assert (root / "state.json").is_file()
    assert (root / "stack" / "demotool").is_file()
    assert _run_tool(root).stdout.strip() == "demotool 1.0.0"


def test_nonroot_root_install_derives_user_scope_and_needs_no_privilege(tmp_path, capsys):
    ns = render_ns(tmp_path)  # no wheels: fast, no pip
    use_bundles(ns, tmp_path / "b")
    make_bundle(tmp_path / "b", V1, files={"README": b"r\n"})
    custom = tmp_path / "mine" / "instance"
    custom.parent.mkdir()
    with mock.patch.object(ns["os"], "geteuid", return_value=1000):
        ns["do_install"](args(version=V1, scope=None, root=str(custom)), None)
    assert (custom / "state.json").is_file()
    out = capsys.readouterr().out
    assert f"root={custom}" in out and "scope=user" in out
    assert not Path(ns["INSTALL_DIR_SYSTEM"]).exists()


def test_scope_system_with_root_as_nonroot_is_refused_exit_3(tmp_path):
    ns = render_ns(tmp_path)
    use_bundles(ns, tmp_path / "b")
    make_bundle(tmp_path / "b", V1, files={"README": b"r\n"})
    custom = tmp_path / "custom"
    custom.mkdir()
    with mock.patch.object(ns["os"], "geteuid", return_value=1000):
        with _exits(3):
            ns["do_install"](args(version=V1, scope="system", root=str(custom)), None)
    assert not (custom / "state.json").exists()


def test_explicit_user_scope_with_root_as_root_is_honoured(tmp_path, capsys):
    ns = _wheel_project(tmp_path)
    _release(tmp_path, V1, "1.0.0")
    custom = tmp_path / "custom"
    custom.mkdir()
    install(ns, version=V1, root=str(custom), scope="user")
    assert (custom / "state.json").is_file()
    assert "scope=user" in capsys.readouterr().out
    assert _run_tool(custom).stdout.strip() == "demotool 1.0.0"


# ─── a MOVED instance (root renamed on disk) ─────────────────────────────────


def test_moved_root_status_update_rollback_repair_and_work_at_the_new_path(tmp_path, capsys):
    ns = _wheel_project(tmp_path)
    _release(tmp_path, V1, "1.0.0")
    _release(tmp_path, V2, "2.0.0")
    old = tmp_path / "old-root"
    old.mkdir()
    install(ns, version=V1, root=str(old), scope=None)
    assert _run_tool(old).stdout.strip() == "demotool 1.0.0"
    new = tmp_path / "new-root"
    old.rename(new)
    capsys.readouterr()

    # Without any transaction: the venv's direct interpreter works (symlink) and the
    # stub is root-independent, but the INSTALLED console script's shebang still names
    # the old root, so running it directly fails.
    direct = subprocess.run(
        [str(new / "current" / "venv" / "bin" / "python"), "-c", "print('ok')"],
        capture_output=True, text=True,
    )
    assert direct.returncode == 0 and direct.stdout.strip() == "ok"
    assert _run_tool(new).returncode != 0, "stale shebang must fail before a repair"
    assert str(old) not in (new / "stack" / "demotool").read_text()

    # status --root NEW prints and never writes; no repair happens there.
    ns["do_status"](args(scope=None, root=str(new), version=None))
    out = capsys.readouterr().out
    assert f"root={new}" in out and "current:  demo-v1.0.0" in out

    # update --root NEW (to V2) repairs the old release's venv and leaves the new
    # release, stubs and launchers working at NEW.
    v1_release = (new / "current").resolve()
    update(ns, root=str(new), version=V2, scope=None)
    assert _run_tool(new).stdout.strip() == "demotool 2.0.0"
    current = new / "current" / "venv" / "bin" / "demotool"
    assert str(new) in current.read_text(), "the repaired shebang names NEW"
    assert str(old) not in current.read_text()
    for rel in ("pyvenv.cfg", "bin/activate", "bin/demotool"):
        text = (v1_release / "venv" / rel).read_text()
        assert str(old) not in text, f"V1 {rel} still names the old root"
        assert str(new) in text, f"V1 {rel} does not name the new root"
    stub = (new / "stack" / "demotool").read_text()
    assert str(old) not in stub and "current/venv/bin/demotool" in stub
    assert os.readlink(new / "bin" / "demotool") == "../current/venv/bin/demotool"

    # rollback --root NEW goes back to V1 (whose venv was repaired by the update) and works.
    rollback(ns, root=str(new), version=None, scope=None)
    assert _run_tool(new).stdout.strip() == "demotool 1.0.0"


def test_update_at_the_same_tag_rewrites_a_pre_dec022_absolute_stub(tmp_path):
    ns = _wheel_project(tmp_path)
    _release(tmp_path, V1, "1.0.0")
    root = tmp_path / "root"
    root.mkdir()
    install(ns, version=V1, root=str(root), scope=None)

    # Simulate a pre-DEC-022 install: the stub baked the absolute root and the sync
    # record matches what is on disk (so the local-modification guard is NOT the trigger).
    old_stub = (
        "#!/bin/sh\n"
        f"# cmru installer stub: runs the demotool pinned by this installation "
        f"({root}/current); do not edit\n"
        f'exec "{root}/current/venv/bin/demotool" "$@"\n'
    ).encode()
    stub_path = root / "stack" / "demotool"
    stub_path.write_bytes(old_stub)
    os.chmod(stub_path, 0o755)
    _set_record_sha(root, "demotool", hashlib.sha256(old_stub).hexdigest())
    assert _run_tool(root).stdout.strip() == "demotool 1.0.0"

    update(ns, version=V1, root=str(root), scope=None)  # same tag and variant
    text = stub_path.read_text()
    assert str(root) not in text
    assert "SELF_DIR=" in text and "current/venv/bin/demotool" in text
    assert _record(root)["files"]["demotool"]["sha256"] == sha(stub_path.read_bytes())
    assert _run_tool(root).stdout.strip() == "demotool 1.0.0"


# ─── the adapter learns the resolved scope through CMRU_INSTALLER_SCOPE ──────


def _adapter_project(tmp_path):
    ns = render_ns(tmp_path, entrypoint="adapter.py")
    use_bundles(ns, tmp_path / "b")
    adapter = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "release = Path(sys.argv[sys.argv.index('--release-root') + 1])\n"
        "root = release.parents[2]\n"
        "with open(root / 'adapter-env.log', 'a') as fh:\n"
        "    fh.write(f\"{os.environ.get('CMRU_INSTALLER_SCOPE', '')} {sys.argv[1]}\\n\")\n"
    ).encode()
    make_bundle(tmp_path / "b", V1, files={"adapter.py": adapter, "README": b"r\n"})
    return ns


def test_adapter_receives_the_resolved_scope_every_way(tmp_path):
    ns = _adapter_project(tmp_path)
    first = tmp_path / "first"
    first.mkdir()
    install(ns, version=V1, root=str(first), scope=None)
    assert (first / "adapter-env.log").read_text() == "system bootstrap\n"

    second = tmp_path / "second"
    second.mkdir()
    with mock.patch.object(ns["os"], "geteuid", return_value=1000):
        ns["do_install"](args(version=V1, scope=None, root=str(second)), None)
    assert (second / "adapter-env.log").read_text() == "user bootstrap\n"

    third = tmp_path / "third"
    third.mkdir()
    install(ns, version=V1, root=str(third), scope="user")
    assert (third / "adapter-env.log").read_text() == "user bootstrap\n"

    ns["do_status"](args(scope="user", root=str(third), version=None))
    assert (third / "adapter-env.log").read_text() == "user bootstrap\nuser health\n"


def test_same_tag_update_runs_adapter_apply_unconditionally_and_retries_after_failure(
    tmp_path,
):
    """DEC-022 fix2: a moved adapter-only root (no wheel venv) is repaired on a
    same-tag update, and a failed adapter apply is retried even though nothing
    changed since the first attempt."""
    ns = render_ns(tmp_path, entrypoint="adapter.py")
    use_bundles(ns, tmp_path / "b")
    adapter = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "release = Path(sys.argv[sys.argv.index('--release-root') + 1])\n"
        "root = release.parents[2]\n"
        "with open(root / 'adapter-env.log', 'a') as fh:\n"
        "    fh.write(f\"{os.environ.get('CMRU_INSTALLER_SCOPE', '')} {sys.argv[1]}\\n\")\n"
        "if sys.argv[1] == 'apply' and (root / 'fail-apply').exists():\n"
        "    raise SystemExit(1)\n"
    ).encode()
    make_bundle(tmp_path / "b", V1, files={"adapter.py": adapter, "README": b"r\n"})
    old = tmp_path / "old-root"
    old.mkdir()
    install(ns, version=V1, root=str(old), scope=None)
    assert (old / "adapter-env.log").read_text() == "system bootstrap\n"
    new = tmp_path / "new-root"
    old.rename(new)
    (new / "fail-apply").write_text("", encoding="utf-8")
    with _exits(1):
        update(ns, version=V1, root=str(new), scope=None)
    assert (new / "adapter-env.log").read_text() == "system bootstrap\nsystem apply\n"
    (new / "fail-apply").unlink()
    update(ns, version=V1, root=str(new), scope=None)  # same tag: nothing else changed
    assert (new / "adapter-env.log").read_text() == (
        "system bootstrap\nsystem apply\nsystem apply\n"
    )


_ADAPTER_RUNS_DEMOTOOL = (
    "import sys, subprocess\n"
    "from pathlib import Path\n"
    "release = Path(sys.argv[sys.argv.index('--release-root') + 1])\n"
    "root = release.parents[2]\n"
    "with open(root / 'adapter-env.log', 'a') as fh:\n"
    "    fh.write(f\"{sys.argv[1]}\\n\")\n"
    "if sys.argv[1] == 'rollback':\n"
    "    subprocess.run([str(release.parent / 'venv' / 'bin' / 'demotool')], check=True)\n"
).encode()


def test_rollback_as_first_mutating_verb_on_moved_root_repairs_venv_before_adapter(tmp_path):
    """DEC-022 fix2: rolling back a moved root as the FIRST mutating verb must repair
    the target venv before the adapter runs, so an adapter rollback that executes a
    release console script succeeds."""
    ns = render_ns(
        tmp_path, stable_dir="stack", stub_launchers=["demotool"], launchers=["demotool"],
        wheel_specs=[("vendor/demotool-*.whl", "demotool")], entrypoint="adapter.py",
    )
    use_bundles(ns, tmp_path / "b")
    _release(tmp_path, V1, "1.0.0", files={"adapter.py": _ADAPTER_RUNS_DEMOTOOL})
    _release(tmp_path, V2, "2.0.0", files={"adapter.py": _ADAPTER_RUNS_DEMOTOOL})
    old = tmp_path / "old-root"
    old.mkdir()
    install(ns, version=V1, root=str(old), scope=None)
    update(ns, version=V2, root=str(old), scope=None)
    new = tmp_path / "new-root"
    old.rename(new)
    rollback(ns, root=str(new), version=None, scope=None)
    assert (new / "adapter-env.log").read_text() == "bootstrap\napply\nrollback\n"
    assert _run_tool(new).stdout.strip() == "demotool 1.0.0"
