"""Offline installer test: the committed get.py installs a fixture bundle into a temp root.

No network (sockets are blocked in-process, pip runs with --no-index inside get.py), a stub
`docker` on PATH, fake ciu/dependency wheels. What is REAL: the committed get.py, the real
installer/adapter.py, the real stack templates, cmru's generic bundle manifest writer, and a
real `git init` of the instance root.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
import shlex
import socket
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
TAG = "apache-mariadb-v9.9.9"
TAG2 = "apache-mariadb-v9.9.10"

try:
    import cmru.manifest  # noqa: F401  (the real manifest writer builds the fixture bundles)
except ImportError as exc:
    # This is the only end-to-end test of the installer: a missing cmru must be a failure,
    # not a green skip. The single, explicit opt-out is APACHE_MARIADB_ALLOW_INSTALLER_SKIP=1.
    if os.environ.get("APACHE_MARIADB_ALLOW_INSTALLER_SKIP") == "1":
        pytest.skip(f"cmru is not importable (explicit opt-out): {exc}", allow_module_level=True)
    pytest.fail(
        f"cmru.manifest is not importable ({exc}); the installer test cannot run. Install cmru "
        "(tester-unified ships it) or set APACHE_MARIADB_ALLOW_INSTALLER_SKIP=1 to skip "
        "deliberately.",
        pytrace=False,
    )


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ADAPTER = _load("apache_mariadb_adapter", ROOT / "installer" / "adapter.py")
from cmru.manifest import build_bundle_manifest, write_manifest  # noqa: E402


def make_wheel(directory: Path, dist: str, version: str, console: str | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    dist_info = f"{dist}-{version}.dist-info"
    files = {
        f"{dist}/__init__.py": f"def main():\n    print({dist!r}, {version!r})\n".encode(),
        f"{dist_info}/METADATA": f"Metadata-Version: 2.1\nName: {dist}\nVersion: {version}\n".encode(),
        f"{dist_info}/WHEEL": b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    if console:
        files[f"{dist_info}/entry_points.txt"] = f"[console_scripts]\n{console} = {dist}:main\n".encode()
    record = [
        f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()},{len(d)}"
        for n, d in files.items()
    ] + [f"{dist_info}/RECORD,,"]
    files[f"{dist_info}/RECORD"] = ("\n".join(record) + "\n").encode()
    path = directory / f"{dist}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


# The stack files the release ships (bundle.toml copy allowlist), read from the real project.
_SHIPPED_DIRS = ("hooks", "templates", "php", "versions", "docs", "installer", "web")
_SHIPPED_FILES = (
    "VERSION", "README.md", ".gitignore", "bootstrap.sh", "bootstrap.env", "run-gate.toml",
    "ciu.compose.yml.j2", "ciu.compose.init.yml.j2", "ciu.compose.configure.yml.j2",
    "ciu.defaults.toml.j2", "ciu.global.defaults.toml.j2",
)


def make_bundle(workdir: Path, tag: str, variant: str, marker: str) -> dict:
    """A bundle shaped like cmru handler bundle-build's output."""
    stage = workdir / "stage" / tag
    for rel in _SHIPPED_FILES:
        target = stage / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / rel).read_bytes())
    for directory in _SHIPPED_DIRS:
        for source in sorted((ROOT / directory).rglob("*")):
            if not source.is_file():
                continue
            target = stage / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
    (stage / "marker.txt").write_text(marker, encoding="utf-8")
    wheels = stage / "wheels"
    make_wheel(wheels, "ciu", "7.31.1", console="ciu")
    for dist in ("jinja2", "markupsafe", "pyyaml", "tomli_w", "cli_extended"):
        make_wheel(wheels, dist, "1.0.0")
    manifest = build_bundle_manifest(project="apache-mariadb", tag=tag, bundle_root=stage)
    write_manifest(manifest, stage / "manifest.json")
    asset = workdir / f"{tag}-{variant}.tar.xz"
    with tarfile.open(asset, "w:xz") as archive:
        archive.add(stage, arcname=tag)
    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    (workdir / f"{asset.name}.sha256").write_text(f"{digest}  {asset.name}\n", encoding="utf-8")
    return manifest


@pytest.fixture()
def env(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    docker.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    # Never touch a real systemd directory from a test. The adapter subprocess gets
    # its scope from CMRU_INSTALLER_SCOPE; the subprocess tests below pass --scope
    # user so its units land under the temp XDG_CONFIG_HOME. In-process adapter
    # tests point SYSTEMD_SYSTEM_DIR at a temp directory as well.
    monkeypatch.setattr(ADAPTER, "SYSTEMD_SYSTEM_DIR", tmp_path / "systemd-system")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))

    served = tmp_path / "served"
    served.mkdir()
    make_bundle(served, TAG, "py313", "one")
    make_bundle(served, TAG2, "py313", "two")

    get_py = ROOT / "get.py"
    ns: dict = {"__file__": str(get_py), "__name__": "apache_mariadb_get"}
    exec(compile(get_py.read_text(encoding="utf-8"), str(get_py), "exec"), ns)
    root = tmp_path / "instance"
    ns["INSTALL_DIR_SYSTEM"] = str(root)

    def fake_download(tag, name, dest, token):
        import shutil
        shutil.copy2(served / name, dest)

    ns["_download_asset"] = fake_download

    def refuse(*_a, **_k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)

    answers = tmp_path / "answers.toml"
    answers.write_text("auto_update_timer = false\n", encoding="utf-8")
    return ns, root, answers


@contextlib.contextmanager
def as_root(ns):
    real_uid = os.getuid()
    original = ns["_expected_owner"]
    ns["_expected_owner"] = lambda: real_uid
    try:
        with mock.patch.object(ns["os"], "geteuid", return_value=0):
            yield
    finally:
        ns["_expected_owner"] = original


def run(ns, verb, answers=None, **kw):
    base = dict(version=None, scope="system", variant="py313", config=None,
                unattended=True, answers=str(answers) if answers else None)
    base.update(kw)
    with as_root(ns):
        ns[verb](argparse.Namespace(**base), None)


def git_count(stack: Path) -> int:
    out = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=stack, check=True,
                         capture_output=True, text=True).stdout
    return int(out)


def test_install_update_rollback_offline(env):
    ns, root, answers = env
    stack = root / "stack"

    run(ns, "do_install", answers, version=TAG)

    # get.py bootstraps the CIU root; the stack's own wrapper owns site settings.
    assert (stack / "ciu.defaults.toml.j2").is_file()
    assert (stack / "ciu.global.defaults.toml.j2").is_file()
    assert (stack / "templates" / "site-index.php").is_file()
    assert (stack / "php" / "Dockerfile").is_file()
    assert (stack / "marker.txt").read_text() == "one"
    assert not list(stack.glob("wheels")), "wheels are not synced into the stack"
    assert "**/.ciu/" in (stack / ".gitignore").read_text()
    assert git_count(stack) == 1

    # the bundled ciu runs through the stub and the launchers are in place
    stub = stack / "ciu"
    assert os.access(stub, os.X_OK)
    assert "current/venv/bin/ciu" in stub.read_text()
    # The lane puts the worktree's ciu source tree on PYTHONPATH; a real host does
    # not, and the stub must resolve the venv's bundled wheel instead.
    clean_env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    stub_run = subprocess.run([str(stub)], capture_output=True, text=True, env=clean_env)
    assert stub_run.returncode == 0, (stub_run.returncode, stub_run.stdout, stub_run.stderr)
    assert stub_run.stdout.strip() == "ciu 7.31.1", (stub_run.stdout, stub_run.stderr)
    assert os.readlink(root / "bin" / "ciu") == "../current/venv/bin/ciu"
    assert (root / "bin" / "apache-mariadb-installer").is_file()
    launcher = root / "bin" / "apache-mariadb"
    assert launcher.is_file() and os.access(launcher, os.X_OK)
    text = launcher.read_text()
    assert f'ROOT="{root}"' in text
    assert "exec bash \"$STACK/bootstrap.sh\" \"$@\"" in text
    assert 'APACHE_MARIADB_PYTHON="$ROOT/current/venv/bin/python"' in text
    assert 'PATH="$STACK:$PATH"' in text

    # no timer was asked for: no unit file exists anywhere
    assert not (ADAPTER.SYSTEMD_SYSTEM_DIR / "apache-mariadb-update.timer").exists()

    # Operator config and ciu runtime state survive an update unchanged.
    (stack / ".ciu").mkdir()
    (stack / ".ciu" / "state").write_text("keep")
    (stack / "vol-web-html").mkdir()
    (stack / "vol-web-html" / "index.php").write_text("operator content")
    run(ns, "do_update", None, version=TAG2)
    assert (stack / "marker.txt").read_text() == "two"
    assert (stack / ".ciu" / "state").read_text() == "keep"
    assert (stack / "vol-web-html" / "index.php").read_text() == "operator content"
    assert git_count(stack) == 1

    run(ns, "do_rollback", None)
    assert (stack / "marker.txt").read_text() == "one"
    assert (stack / ".ciu" / "state").read_text() == "keep"


def test_wrong_variant_is_refused(env):
    ns, root, answers = env
    with pytest.raises(SystemExit):
        run(ns, "do_install", answers, version=TAG, variant="py399")
    assert not (root / "stack").exists()


def test_no_answers_file_asks_for_variant_and_unattended_defaults_the_timer_off(env):
    ns, root, _ = env
    # Without an answers file, --unattended uses the question's default (timer off).
    run(ns, "do_install", None, version=TAG)
    assert (root / "stack" / ".git").is_dir()
    assert not (ADAPTER.SYSTEMD_SYSTEM_DIR / "apache-mariadb-update.timer").exists()


def test_auto_update_question_answer_true_installs_the_timer_units(env, tmp_path):
    """Explicit --scope user: the adapter subprocess receives CMRU_INSTALLER_SCOPE=user,
    writes its units under the test's XDG_CONFIG_HOME and no systemctl is run."""
    ns, root, _ = env
    answers = tmp_path / "answers-on.toml"
    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    run(ns, "do_install", answers, version=TAG, root=str(root), scope="user")
    directory = tmp_path / "xdg-config" / "systemd" / "user"
    timer = directory / "apache-mariadb-update.timer"
    service = directory / "apache-mariadb-update.service"
    assert timer.is_file() and service.is_file(), sorted(directory.glob("*"))
    timer_text = timer.read_text()
    assert "OnCalendar=weekly" in timer_text
    assert "Persistent=true" in timer_text
    assert "Unit=apache-mariadb-update.service" in timer_text
    service_text = service.read_text()
    assert f'ExecStart=/usr/bin/env python3 "{root}/bin/apache-mariadb-installer" update --scope user --root "{root}"' in service_text
    assert "Type=oneshot" in service_text
    assert not (ADAPTER.SYSTEMD_SYSTEM_DIR / "apache-mariadb-update.timer").exists()


def test_auto_update_answer_false_removes_a_previous_timer_unit(tmp_path, monkeypatch, capsys):
    instance = tmp_path / "instance"
    instance.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "system")
    directory = tmp_path / "units"
    monkeypatch.setattr(ADAPTER, "SYSTEMD_SYSTEM_DIR", directory)
    answers = tmp_path / "answers.toml"
    monkeypatch.setenv("CMRU_INSTALLER_ANSWERS", str(answers))

    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    calls: list[list[str]] = []
    ADAPTER.configure_auto_update(
        instance, systemctl_fn=lambda argv: calls.append(argv) or True,
        systemctl_available=True, out=lambda _line: None,
    )
    assert (directory / "apache-mariadb-update.timer").is_file()
    assert calls[-1] == ["enable", "--now", "apache-mariadb-update.timer"]

    answers.write_text("auto_update_timer = false\n", encoding="utf-8")
    calls.clear()
    ADAPTER.configure_auto_update(
        instance, systemctl_fn=lambda argv: calls.append(argv) or True,
        systemctl_available=True, out=lambda _line: None,
    )
    assert not (directory / "apache-mariadb-update.timer").exists()
    assert calls == [["disable", "--now", "apache-mariadb-update.timer"]]


def test_auto_update_without_systemctl_writes_units_and_prints_the_command(tmp_path, monkeypatch):
    instance = tmp_path / "instance"
    instance.mkdir()
    directory = tmp_path / "units-no-systemd"
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "system")
    monkeypatch.setattr(ADAPTER, "SYSTEMD_SYSTEM_DIR", directory)
    answers = tmp_path / "answers.toml"
    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    monkeypatch.setenv("CMRU_INSTALLER_ANSWERS", str(answers))
    lines: list[str] = []
    ADAPTER.configure_auto_update(instance, systemctl_available=False, out=lines.append)
    assert (directory / "apache-mariadb-update.timer").is_file()
    assert any("systemctl daemon-reload && systemctl enable --now apache-mariadb-update.timer" in line
               for line in lines), lines


def test_user_scope_timer_writes_user_units_and_prints_user_commands(tmp_path, monkeypatch):
    instance = tmp_path / "user-instance"
    instance.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "user")
    answers = tmp_path / "answers.toml"
    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    monkeypatch.setenv("CMRU_INSTALLER_ANSWERS", str(answers))
    lines: list[str] = []
    calls: list[list[str]] = []
    ADAPTER.configure_auto_update(
        instance, systemctl_fn=lambda argv: calls.append(argv) or True,
        systemctl_available=True, out=lines.append,
    )
    user_dir = tmp_path / "xdg" / "systemd" / "user"
    assert (user_dir / "apache-mariadb-update.timer").is_file()
    assert not calls, "a user-scope install must not call systemctl as root"
    assert any("systemctl --user enable --now apache-mariadb-update.timer" in line for line in lines), lines
    service = (user_dir / "apache-mariadb-update.service").read_text()
    assert f'update --scope user --root "{instance}"' in service


def test_timer_exec_start_names_the_instance_root_after_shlex_split(tmp_path, monkeypatch):
    """Witness: ExecStart carries --root <instance root>, quoted for systemd, so the
    timer's update cannot target the scope default root instead of this instance."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    instance = tmp_path / "an instance with a space"
    instance.mkdir()
    answers = tmp_path / "answers.toml"
    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    monkeypatch.setenv(ADAPTER.ANSWERS_ENV, str(answers))
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "user")
    ADAPTER.configure_auto_update(instance, systemctl_available=False, out=lambda _line: None)
    service = (
        tmp_path / "xdg" / "systemd" / "user" / "apache-mariadb-update.service"
    ).read_text()
    exec_line = next(line for line in service.splitlines() if line.startswith("ExecStart="))
    argv = shlex.split(exec_line[len("ExecStart="):])
    assert argv == [
        "/usr/bin/env",
        "python3",
        f"{instance}/bin/apache-mariadb-installer",
        "update",
        "--scope",
        "user",
        "--root",
        str(instance),
    ]
    assert argv[argv.index("--root") + 1] == str(instance)


def test_timer_units_escape_systemd_specifiers_and_variables(tmp_path, monkeypatch):
    """DEC-022 fix2: `%` and `$` are expanded by systemd even inside double quotes, so
    the quoted ExecStart arguments double them and Description doubles `%`."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    instance = tmp_path / "odd%root$name"
    instance.mkdir()
    answers = tmp_path / "answers.toml"
    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    monkeypatch.setenv(ADAPTER.ANSWERS_ENV, str(answers))
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "user")
    ADAPTER.configure_auto_update(instance, systemctl_available=False, out=lambda _line: None)
    unit_dir = tmp_path / "xdg" / "systemd" / "user"
    service = (unit_dir / "apache-mariadb-update.service").read_text()
    timer = (unit_dir / "apache-mariadb-update.timer").read_text()
    desc_escaped = str(instance).replace("%", "%%")
    assert f"Description=apache-mariadb bundle auto-update ({desc_escaped})" in service
    assert f"Description=Periodic apache-mariadb bundle update ({desc_escaped})" in timer
    exec_line = next(line for line in service.splitlines() if line.startswith("ExecStart="))
    exec_escaped = str(instance).replace("%", "%%").replace("$", "$$")
    assert f'"{exec_escaped}/bin/apache-mariadb-installer"' in exec_line
    assert f'--root "{exec_escaped}"' in exec_line
    argv = [part.replace("%%", "%").replace("$$", "$")
            for part in shlex.split(exec_line[len("ExecStart="):])]
    assert argv == [
        "/usr/bin/env", "python3", f"{instance}/bin/apache-mariadb-installer",
        "update", "--scope", "user", "--root", str(instance),
    ]


def test_adapter_scope_comes_from_cmru_installer_scope_not_the_path(tmp_path, monkeypatch):
    """DEC-022: the resolved scope is an input, not `root == /srv/...`."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(ADAPTER, "SYSTEMD_SYSTEM_DIR", tmp_path / "units")
    monkeypatch.delenv(ADAPTER.SCOPE_ENV, raising=False)
    with mock.patch.object(ADAPTER.os, "geteuid", return_value=0):
        assert ADAPTER.install_scope(Path("/any/root")) == "system"
    with mock.patch.object(ADAPTER.os, "geteuid", return_value=1000):
        assert ADAPTER.install_scope(Path("/srv/apache-mariadb-instance")) == "user"
    # Empty derives too; any other non-empty value is refused, never guessed.
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "")
    with mock.patch.object(ADAPTER.os, "geteuid", return_value=0):
        assert ADAPTER.install_scope(Path("/any/root")) == "system"
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "sys")
    with pytest.raises(ValueError, match="CMRU_INSTALLER_SCOPE"):
        ADAPTER.install_scope(Path("/any/root"))
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "system")
    with mock.patch.object(ADAPTER.os, "geteuid", return_value=1000):
        assert ADAPTER.install_scope(Path("/srv/apache-mariadb-instance")) == "system"
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "user")
    with mock.patch.object(ADAPTER.os, "geteuid", return_value=0):
        assert ADAPTER.install_scope(Path("/srv/apache-mariadb-instance")) == "user"

    instance = tmp_path / "anywhere"
    instance.mkdir()
    answers = tmp_path / "answers.toml"
    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    monkeypatch.setenv(ADAPTER.ANSWERS_ENV, str(answers))
    monkeypatch.setenv(ADAPTER.SCOPE_ENV, "system")
    ADAPTER.configure_auto_update(instance, systemctl_available=False, out=lambda _line: None)
    service = (tmp_path / "units" / "apache-mariadb-update.service").read_text()
    assert f'"{instance}/bin/apache-mariadb-installer" update --scope system --root "{instance}"' in service


def test_install_at_a_custom_root_with_user_scope_writes_launcher_and_units_there(
    env, tmp_path,
):
    ns, default_root, _ = env
    custom = tmp_path / "srv" / "apache-mariadb-instance-custom"
    custom.parent.mkdir()
    answers = tmp_path / "answers-on.toml"
    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    run(ns, "do_install", answers, version=TAG, root=str(custom), scope="user")
    assert not default_root.exists(), "the default root must stay untouched"
    launcher = custom / "bin" / "apache-mariadb"
    assert f'ROOT="{custom}"' in launcher.read_text()
    stub = custom / "stack" / "ciu"
    assert str(custom) not in stub.read_text()
    clean_env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    got = subprocess.run([str(stub)], capture_output=True, text=True, env=clean_env)
    assert got.returncode == 0, (got.returncode, got.stdout, got.stderr)
    assert got.stdout.strip() == "ciu 7.31.1"
    service = (
        tmp_path / "xdg-config" / "systemd" / "user" / "apache-mariadb-update.service"
    ).read_text()
    assert (
        f'ExecStart=/usr/bin/env python3 "{custom}/bin/apache-mariadb-installer" '
        f'update --scope user --root "{custom}"'
    ) in service


def test_moved_instance_status_and_same_tag_update_repair_at_the_new_root(
    env, tmp_path, capsys,
):
    ns, _default_root, _ = env
    old = tmp_path / "old" / "instance"
    old.parent.mkdir()
    answers = tmp_path / "answers-on.toml"
    answers.write_text("auto_update_timer = true\n", encoding="utf-8")
    run(ns, "do_install", answers, version=TAG, root=str(old), scope="user")
    assert f'ROOT="{old}"' in (old / "bin" / "apache-mariadb").read_text()
    service_path = (
        tmp_path / "xdg-config" / "systemd" / "user" / "apache-mariadb-update.service"
    )
    assert str(old) in service_path.read_text()
    new = tmp_path / "new" / "instance"
    new.parent.mkdir()
    old.rename(new)
    assert not old.exists()
    clean_env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}

    # status --root NEW prints and the adapter health check passes; it writes nothing,
    # so the venv console scripts still carry the old path in their shebang.
    capsys.readouterr()
    ns["do_status"](argparse.Namespace(scope=None, root=str(new), version=None))
    status_out = capsys.readouterr().out
    assert f"root={new}" in status_out and "health check passed." in status_out
    stale = subprocess.run([str(new / "stack" / "ciu")], capture_output=True,
                           text=True, env=clean_env)
    assert stale.returncode != 0, "stale shebang must fail before a repair"

    # update --root NEW at the same tag repairs the venv and runs adapter apply, which
    # rewrites the launcher and the timer unit for the NEW root and the user scope.
    run(ns, "do_update", None, version=TAG, root=str(new), scope="user")
    assert f'ROOT="{new}"' in (new / "bin" / "apache-mariadb").read_text()
    service_text = service_path.read_text()
    assert str(new) in service_text and str(old) not in service_text
    assert f'update --scope user --root "{new}"' in service_text
    got = subprocess.run([str(new / "stack" / "ciu")], capture_output=True,
                         text=True, env=clean_env)
    assert got.returncode == 0 and got.stdout.strip() == "ciu 7.31.1", got
    got_bin = subprocess.run([str(new / "bin" / "ciu"), "--version"], capture_output=True,
                             text=True, env=clean_env)
    assert got_bin.returncode == 0 and got_bin.stdout.strip() == "ciu 7.31.1", got_bin


def test_adapter_bootstraps_the_stack_git_root(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(ADAPTER, "SYSTEMD_SYSTEM_DIR", tmp_path / "units")
    ADAPTER.prepare(tmp_path)
    assert (tmp_path / "stack" / ".git").is_dir()
    assert not (tmp_path / "bin").exists()


def test_adapter_check_requires_the_installed_pieces(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    stack = tmp_path / "stack"
    (stack / "hooks").mkdir(parents=True)
    (stack / "templates").mkdir()
    (stack / "php").mkdir()
    (stack / "php" / "Dockerfile").write_text("FROM scratch\n")
    (stack / "web").mkdir()
    (stack / "web" / "Dockerfile").write_text("FROM scratch\n")
    (stack / "ciu").write_text("#!/bin/sh\n")
    (stack / ".gitignore").write_text("")
    (stack / "bootstrap.sh").write_text("#!/bin/sh\n")
    (stack / "bootstrap.env").write_text("")
    (stack / ".git").mkdir()
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "ciu").write_text("")
    with pytest.raises(RuntimeError, match="bin/apache-mariadb"):
        ADAPTER.check(tmp_path)
    (tmp_path / "bin" / "apache-mariadb").write_text("")
    ADAPTER.check(tmp_path)


def _repack(served: Path, tag: str, mutate) -> None:
    """Re-pack a served bundle after `mutate(stage_dir)`, with a CONSISTENT sha256 sidecar,
    so only the manifest/member checks (not the sidecar check) can catch the tamper."""
    import shutil
    asset = served / f"{tag}-py313.tar.xz"
    work = served / "repack"
    work.mkdir()
    with tarfile.open(asset) as archive:
        archive.extractall(work, filter="data")
    mutate(work / tag)
    asset.unlink()
    with tarfile.open(asset, "w:xz") as archive:
        archive.add(work / tag, arcname=tag)
    shutil.rmtree(work)
    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    (served / f"{asset.name}.sha256").write_text(f"{digest}  {asset.name}\n", encoding="utf-8")


def test_bad_sidecar_sha256_is_refused(env, tmp_path):
    ns, root, answers = env
    sidecar = tmp_path / "served" / f"{TAG}-py313.tar.xz.sha256"
    sidecar.write_text(f"{'0' * 64}  {TAG}-py313.tar.xz\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        run(ns, "do_install", answers, version=TAG)
    assert not (root / "stack").exists()


def test_file_modified_after_manifest_is_refused(env, tmp_path):
    ns, root, answers = env
    _repack(tmp_path / "served", TAG,
            lambda stage: (stage / "marker.txt").write_text("tampered", encoding="utf-8"))
    with pytest.raises(SystemExit):
        run(ns, "do_install", answers, version=TAG)
    assert not (root / "stack").exists()


def test_unlisted_extra_file_is_refused(env, tmp_path):
    ns, root, answers = env
    _repack(tmp_path / "served", TAG,
            lambda stage: (stage / "evil.sh").write_text("#!/bin/sh\n", encoding="utf-8"))
    with pytest.raises(SystemExit):
        run(ns, "do_install", answers, version=TAG)
    assert not (root / "stack").exists()


def test_wheel_replaced_after_manifest_is_refused(env, tmp_path):
    ns, root, answers = env
    _repack(tmp_path / "served", TAG,
            lambda stage: make_wheel(stage / "wheels", "jinja2", "1.0.0").write_bytes(b"not a wheel"))
    with pytest.raises(SystemExit):
        run(ns, "do_install", answers, version=TAG)
    assert not (root / "stack").exists()


def test_extra_wheel_is_refused_even_when_the_generic_manifest_lists_it(
    env, tmp_path, capsys,
):
    ns, root, answers = env

    def add_wheel(stage: Path) -> None:
        wheel = make_wheel(stage / "wheels", "evil", "1.0.0")
        manifest_path = stage / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rel = wheel.relative_to(stage).as_posix()
        manifest["files"][rel] = {
            "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
            "size": wheel.stat().st_size,
            "mode": 0o644,
        }
        manifest_path.write_text(
            json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )

    _repack(tmp_path / "served", TAG, add_wheel)
    with pytest.raises(SystemExit):
        run(ns, "do_install", answers, version=TAG)
    assert not (root / "stack").exists()
    assert (
        "bundle contains wheel(s) absent from [[project.installer.wheels]]: "
        "wheels/evil-1.0.0-py3-none-any.whl"
    ) in capsys.readouterr().err


def test_cmru_generic_manifest_still_lacks_seam_3_distribution_entries(tmp_path, monkeypatch):
    # cmru backlog: KI-208. bundle-build writes no per-distribution entry for the declared
    # [[project.installer.wheels]], so tools/bundle_contract.py verifies wheels against the
    # generic files map and get.py cannot fall back to the core verifier. When cmru owns the
    # per-distribution manifest contract, drop this oracle together with that shim.
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    manifest = make_bundle(tmp_path / "served", TAG, "py313", "one")
    installer = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))["project"]["installer"]
    distributions = {wheel["distribution"] for wheel in installer["wheels"]}

    assert set(manifest) == {"schema_version", "project", "tag", "created", "files"}
    assert distributions.isdisjoint(manifest)


def test_locally_modified_synced_file_blocks_update_until_overwrite_local(env):
    ns, root, answers = env
    stack = root / "stack"
    run(ns, "do_install", answers, version=TAG)
    (stack / "marker.txt").write_text("operator change", encoding="utf-8")
    with pytest.raises(SystemExit):
        run(ns, "do_update", None, version=TAG2)
    assert (stack / "marker.txt").read_text() == "operator change"
    run(ns, "do_update", None, version=TAG2, overwrite_local=True)
    assert (stack / "marker.txt").read_text() == "two"
