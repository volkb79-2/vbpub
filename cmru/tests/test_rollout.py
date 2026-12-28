"""Post-transaction rollout contracts, including the reference hook's remote check."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import rollout
from cmru.config import load_forge_config


ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "scripts/hooks/hook-install-artifact.sh"


def _config_text(extra: str = "", artifacts: str = "wheel") -> str:
    return f'''schema_version = 1
[github]
owner = "octocat"
repo = "demo"
owner_type = "user"
token_source = "cmru"
[targets]
host = "github"
registry = []
[runtime]
kind = "none"
[project]
id = "demo"
description = "test"
prefix = "demo-v"
artifacts = ["{artifacts}"]
{extra}
[project.version]
strategy = "scm"
bump = "conventional"
[project.release]
git_tag = true
build_step = "build"
[steps.run-tests]
quiet = true
commands = [{{ label = "test", argv = ["true"], cwd = "." }}]
[steps.build]
quiet = true
commands = [{{ label = "build", argv = ["true"], cwd = "." }}]
[steps.push]
quiet = true
commands = [{{ label = "push", argv = ["true"], cwd = "." }}]
'''


def _load(tmp_path: Path, text: str):
    path = tmp_path / "cmru.toml"
    path.write_text(text, encoding="utf-8")
    return load_forge_config(path).projects["demo"]


@pytest.mark.parametrize("extra,artifacts,problem", [
    ('[project.auto_install]\nafter_build = ["venv:/opt/mdt/venv"]', "tarball", "wheel-only"),
    ('[project.auto_install]\nafter_build = ["venv:relative"]', "wheel", "venv:relative"),
    ('[project.auto_install]\nafter_build = ["venv:/a", "venv:/b"]', "wheel", "at most one"),
    ('[project.remote_rollout]\nafter_release = ["dc-rollout:relative"]', "wheel", "dc-rollout:relative"),
    ('[project.remote_rollout]\nafter_release = ["dc-rollout:/a", "dc-rollout:/b"]', "wheel", "at most one"),
    ('[project.auto_install]\nafter_release = ["venv:/opt/mdt/venv"]', "bundle", "bundle"),
    ('[project.remote_rollout]\nafter_release = ["dc-rollout:/missing"]', "bundle", "bundle"),
    ('[project.remote_rollout]\nother = []', "wheel", "unknown keys"),
    ('auto_install = "venv:/opt/mdt/venv"', "wheel", "must be a table"),
    ('remote_rollout = "dc-rollout:/hook"', "wheel", "must be a table"),
])
def test_config_refusals_name_project_and_destination(tmp_path, capsys, extra, artifacts, problem):
    with pytest.raises(SystemExit) as exc:
        _load(tmp_path, _config_text(extra, artifacts))
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "project.demo" in error
    assert problem in error


def test_remote_path_need_not_exist_at_parse_but_is_checked_at_run(tmp_path):
    project = _load(tmp_path, _config_text(
        '[project.remote_rollout]\nafter_release = ["dc-rollout:/missing/hook"]'
    ))
    assert project.remote_rollout["after_release"] == ("dc-rollout:/missing/hook",)
    wheel = _wheel(tmp_path, "released")
    result = rollout.run_post_transaction(
        {"demo": SimpleNamespace(**project.__dict__)}, ["demo"], [wheel.parent.parent],
        {"demo": "demo-v1.2.3"}, channel="released", commit="a" * 40,
    )
    assert result[0]["status"] == "DEGRADED"
    assert "/missing/hook" in result[0]["error"]


def test_non_executable_remote_hook_degrades_with_named_path(tmp_path):
    hook = tmp_path / "not-executable.sh"
    hook.write_text("#!/bin/sh\nexit 0\n")
    project = _load(tmp_path, _config_text(
        f'[project.remote_rollout]\nafter_release = ["dc-rollout:{hook}"]'
    ))
    wheel = _wheel(tmp_path, "released")
    result = rollout.run_post_transaction(
        {"demo": SimpleNamespace(**project.__dict__)}, ["demo"], [wheel.parent.parent],
        {"demo": "demo-v1.2.3"}, channel="released", commit="a" * 40,
    )
    assert result[0]["status"] == "DEGRADED"
    assert str(hook) in result[0]["error"]


def test_absent_tables_disable_both_boundaries(tmp_path):
    project = _load(tmp_path, _config_text())
    assert project.auto_install == project.remote_rollout == {}
    for boundary in ("after_build", "after_release"):
        assert not rollout.has_destinations({"demo": project}, ["demo"], boundary)


def _wheel(tmp_path: Path, channel: str) -> Path:
    coordinate = "demo-v1.2.3" if channel == "released" else "build-1"
    root = tmp_path / "demo/artifacts" / coordinate
    dist = root / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    wheel = dist / "demo-1.2.3-py3-none-any.whl"
    wheel.write_bytes(b"retained wheel bytes")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    manifest = {
        "project": "demo", "source_commit": "a" * 40,
        "artifacts": [{"directory": "dist", "files": [
            {"path": wheel.name, "sha256": digest, "bytes": str(wheel.stat().st_size)},
        ]}],
    }
    (root / ("release.json" if channel == "released" else "build.json")).write_text(json.dumps(manifest))
    return wheel


def _project(tmp_path: Path, channel: str, hook: Path | None = None):
    boundary = "after_release" if channel == "released" else "after_build"
    return SimpleNamespace(
        name="demo", scm_dist="demo", project_root=tmp_path / "demo",
        auto_install={},
        remote_rollout={boundary: (f"dc-rollout:{hook}",)} if hook else {},
    )


@pytest.mark.parametrize("channel", ["released", "internal"])
def test_hook_argv_provenance_and_channel(tmp_path, monkeypatch, channel):
    wheel = _wheel(tmp_path, channel)
    args_file = tmp_path / "args.txt"
    hook = tmp_path / "hook.sh"
    hook.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$ARGS_FILE"\n'
                    f'echo "ROLLOUT-TARGETS: v1001=ok:{channel} r1002=ok:{channel}"\n')
    hook.chmod(0o755)
    monkeypatch.setenv("ARGS_FILE", str(args_file))
    coordinate = "demo-v1.2.3" if channel == "released" else "build-1"
    outcome = rollout.run_post_transaction(
        {"demo": _project(tmp_path, channel, hook)}, ["demo"], [wheel.parent.parent],
        {"demo": coordinate}, channel=channel, commit="a" * 40,
    )
    assert outcome[0]["status"] == "ok"
    evidence_path = tmp_path / "demo/evidence/cmru-rollout" / f"{coordinate}.json"
    expected = [
        "--artifact", str(wheel), "--sha256", hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "--name", "demo", "--version", "1.2.3", "--channel", channel,
    ]
    if channel == "released":
        expected += ["--tag", "demo-v1.2.3"]
    expected += ["--evidence", str(evidence_path)]
    assert args_file.read_text().splitlines() == expected
    assert "--host" not in expected and "--hosts" not in expected
    evidence = json.loads(evidence_path.read_text())
    assert evidence["sha256"] == hashlib.sha256(wheel.read_bytes()).hexdigest()
    assert not wheel.with_name(wheel.name + ".sha256").exists()
    assert evidence["remote"]["exit_status"] == 0
    assert evidence["remote"]["targets"] == f"ROLLOUT-TARGETS: v1001=ok:{channel} r1002=ok:{channel}"


def test_remote_only_tarball_uses_its_retained_manifest_digest(tmp_path):
    root = tmp_path / "demo/artifacts/demo-v1.2.3"
    dist = root / "dist"
    dist.mkdir(parents=True)
    archive = dist / "demo-v1.2.3.tar.xz"
    archive.write_bytes(b"tarball bytes")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (root / "release.json").write_text(json.dumps({
        "project": "demo", "source_commit": "a" * 40,
        "artifacts": [{"directory": "dist", "files": [
            {"path": archive.name, "sha256": digest},
        ]}],
    }))
    hook = tmp_path / "generic-hook.sh"
    hook.write_text('#!/bin/sh\necho "ROLLOUT-TARGETS: test=ok:released"\n')
    hook.chmod(0o755)
    project = _project(tmp_path, "released", hook)
    project.artifacts = ("tarball",)
    result = rollout.run_post_transaction(
        {"demo": project}, ["demo"], [root], {"demo": "demo-v1.2.3"},
        channel="released", commit="a" * 40,
    )
    assert result[0]["status"] == "ok"
    evidence = json.loads((tmp_path / "demo/evidence/cmru-rollout/demo-v1.2.3.json").read_text())
    assert evidence["artifact_path"] == str(archive)
    assert evidence["sha256"] == digest


@pytest.mark.parametrize("exit_code,targets", [
    (7, "ROLLOUT-TARGETS: v1001=ok:released r1002=fail:released:remote-failed"),
    (0, ""),
    (0, "ROLLOUT-TARGETS: v1001=ok:internal"),
])
def test_release_hook_degraded_without_undoing_release(tmp_path, exit_code, targets):
    wheel = _wheel(tmp_path, "released")
    hook = tmp_path / "hook.sh"
    hook.write_text(f'#!/bin/sh\necho "remote stderr" >&2\necho "{targets}"\nexit {exit_code}\n')
    hook.chmod(0o755)
    outcome = rollout.run_post_transaction(
        {"demo": _project(tmp_path, "released", hook)}, ["demo"], [wheel.parent.parent],
        {"demo": "demo-v1.2.3"}, channel="released", commit="a" * 40,
    )
    assert outcome[0]["status"] == "DEGRADED"
    assert "remote stderr" in outcome[0]["error"]
    assert wheel.exists()
    assert (wheel.parent.parent / "release.json").exists()
    evidence = json.loads((tmp_path / "demo/evidence/cmru-rollout/demo-v1.2.3.json").read_text())
    assert evidence["remote"]["exit_status"] == exit_code
    assert evidence["remote"]["targets"] == (targets or None)


def test_tampered_retained_wheel_never_reaches_hook(tmp_path):
    wheel = _wheel(tmp_path, "internal")
    wheel.write_bytes(b"tampered")
    hook = tmp_path / "hook.sh"
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o755)
    outcome = rollout.run_post_transaction(
        {"demo": _project(tmp_path, "internal", hook)}, ["demo"], [wheel.parent.parent],
        {"demo": "build-1"}, channel="internal", commit="a" * 40,
    )
    assert outcome[0]["status"] == "DEGRADED"
    assert "digest mismatch" in outcome[0]["error"]


def test_internal_source_commit_mismatch_refuses_push(tmp_path):
    wheel = _wheel(tmp_path, "internal")
    hook = tmp_path / "hook.sh"
    marker = tmp_path / "invoked"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    outcome = rollout.run_post_transaction(
        {"demo": _project(tmp_path, "internal", hook)}, ["demo"], [wheel.parent.parent],
        {"demo": "build-1"}, channel="internal", commit="b" * 40,
    )
    assert outcome[0]["status"] == "DEGRADED"
    assert "differs from build source" in outcome[0]["error"]
    assert not marker.exists()


def test_local_already_current_does_not_invoke_installer(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "released")
    retained = rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")
    project = _project(tmp_path, "released")
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: "1.2.3")
    monkeypatch.setattr(rollout.subprocess, "run", lambda *_a, **_kw: pytest.fail("installer invoked"))
    assert rollout._install_local("venv:/opt/mdt/venv", project, retained) == "already current"


def test_local_current_transaction_writes_no_evidence(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    project = _project(tmp_path, "internal")
    project.auto_install = {"after_build": ("venv:/opt/mdt/venv",)}
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: "1.2.3")
    outcome = rollout.run_post_transaction(
        {"demo": project}, ["demo"], [wheel.parent.parent], {"demo": "build-1"},
        channel="internal", commit="a" * 40,
    )
    assert outcome == [{"name": "demo", "status": "already current"}]
    assert not (tmp_path / "demo/evidence/cmru-rollout/build-1.json").exists()


def test_installed_layout_resolves_override_or_names_it_on_refusal(tmp_path, monkeypatch):
    # An installed module has no sibling vbpub checkout. Resolution must never
    # infer an installer from its site-packages path.
    monkeypatch.setattr(rollout, "__file__", str(tmp_path / "venv/lib/python3.14/site-packages/cmru/rollout.py"))
    monkeypatch.delenv("CMRU_ROLLOUT_INSTALLER", raising=False)
    monkeypatch.setattr(rollout.shutil, "which", lambda _name: None)
    with pytest.raises(rollout.LocalInstallError, match="CMRU_ROLLOUT_INSTALLER") as error:
        rollout._resolve_installer()
    assert "mdt-cockpit/scripts" not in str(error.value)

    installed = tmp_path / "bin/rollout-cockpit-tools.sh"
    installed.parent.mkdir()
    installed.write_text("#!/bin/sh\nexit 0\n")
    installed.chmod(0o755)
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(installed))
    assert rollout._resolve_installer() == installed
    monkeypatch.delenv("CMRU_ROLLOUT_INSTALLER")
    monkeypatch.setattr(rollout.shutil, "which", lambda _name: str(installed))
    assert rollout._resolve_installer() == installed
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", "relative/installer.sh")
    with pytest.raises(rollout.LocalInstallError, match="CMRU_ROLLOUT_INSTALLER must name an absolute"):
        rollout._resolve_installer()


def test_local_install_verifies_exact_version_after_script(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "released")
    retained = rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")
    script = tmp_path / "rollout.sh"
    script.write_text("#!/bin/sh\n" + rollout.INSTALLER_BASE_LINE + "\n"
                      + rollout.INSTALLER_VENV_LINE + "\nexit 0\n")
    script.chmod(0o755)
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(script))
    versions = iter(("1.0.0", "1.2.3"))
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: next(versions))
    called = []
    def fake_run(argv, **_kw):
        called.append(argv)
        staged = Path(argv[0])
        text = staged.read_text()
        assert "base=file://" in text
        assert "venv_prefix=/opt/mdt/venv" in text
        assets = staged.parent / "assets/demo-v1.2.3"
        assert (assets / wheel.name).read_bytes() == wheel.read_bytes()
        assert (assets / (wheel.name + ".sha256")).read_text() == (
            hashlib.sha256(wheel.read_bytes()).hexdigest() + f"  {wheel.name}\n"
        )
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(rollout.subprocess, "run", fake_run)
    assert rollout._install_local("venv:/opt/mdt/venv", _project(tmp_path, "released"), retained) == "installed and verified"
    assert len(called) == 1
    assert Path(called[0][0]).name == "rollout-cockpit-tools.sh"
    assert called[0][1:] == ["--tag", "demo-v1.2.3"]
    versions = iter(("1.0.0", "1.1.0"))
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: next(versions))
    with pytest.raises(rollout.LocalInstallError, match="does not equal 1.2.3"):
        rollout._install_local("venv:/opt/mdt/venv", _project(tmp_path, "released"), retained)


def test_local_installer_source_contract_change_refuses_with_version(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    retained = rollout._retained_artifact(_project(tmp_path, "internal"), [wheel.parent.parent], "build-1", "internal")
    script = tmp_path / "installer.sh"
    script.write_text("#!/bin/sh\nbase=other\nvenv_prefix=/opt/mdt/venv\n")
    script.chmod(0o755)
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(script))
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: "1.0.0")
    with pytest.raises(rollout.LocalInstallError, match=rollout.INSTALLER_SOURCE_CONTRACT_VERSION):
        rollout._install_local("venv:/opt/mdt/venv", _project(tmp_path, "internal"), retained)


def test_internal_local_install_uses_retained_file_url_and_records_after_verification(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    installer = tmp_path / "installer.sh"
    installer.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        + rollout.INSTALLER_BASE_LINE + "\n"
        + rollout.INSTALLER_VENV_LINE + "\n"
        + '[[ "$1" == "--tag" && "$2" == "demo-v1.2.3" ]]\n'
        + 'asset="${base#file://}/$2/demo-1.2.3-py3-none-any.whl"\n'
        + 'expected=$(cut -d" " -f1 "$asset.sha256")\n'
        + 'actual=$(sha256sum "$asset" | cut -d" " -f1)\n'
        + '[[ "$actual" == "$expected" ]]\n'
        + '"$venv_prefix/bin/python" -m pip install "$asset"\n',
    )
    installer.chmod(0o755)
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(installer))
    venv = tmp_path / "target-venv"
    (venv / "bin").mkdir(parents=True)
    version_file = venv / "installed-version"
    version_file.write_text("1.0.0\n")
    python = venv / "bin/python"
    python.write_text(
        '#!/usr/bin/env bash\nset -euo pipefail\n'
        f'version_file={version_file}\n'
        'if [[ "$1" == "-m" ]]; then echo 1.2.3 > "$version_file"; exit 0; fi\n'
        'cat "$version_file"\n'
    )
    python.chmod(0o755)
    project = _project(tmp_path, "internal")
    project.auto_install = {"after_build": (f"venv:{venv}",)}
    result = rollout.run_post_transaction(
        {"demo": project}, ["demo"], [wheel.parent.parent], {"demo": "build-1"},
        channel="internal", commit="a" * 40,
    )
    assert result[0]["status"] == "ok"
    assert version_file.read_text().strip() == "1.2.3"
    evidence = json.loads((tmp_path / "demo/evidence/cmru-rollout/build-1.json").read_text())
    assert evidence["local"]["status"] == "installed and verified"


def test_internal_dev_version_install_passes_pep440_local_tag_to_installer(tmp_path, monkeypatch):
    """CTL-158: a setuptools-scm dev version (0.1.dev19893+gd627d9315) must reach
    the installer as the exact `--tag agctl-v0.1.dev19893+gd627d9315` and be
    installed from the verified retained bytes, then confirmed by metadata."""
    version = "0.1.dev19893+gd627d9315"
    root = tmp_path / "demo/artifacts/build-1"
    dist = root / "dist"
    dist.mkdir(parents=True)
    wheel = dist / f"demo-{version}-py3-none-any.whl"
    wheel.write_bytes(b"dev wheel bytes")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    (root / "build.json").write_text(json.dumps({
        "project": "demo", "source_commit": "a" * 40,
        "artifacts": [{"directory": "dist", "files": [
            {"path": wheel.name, "sha256": digest, "bytes": str(wheel.stat().st_size)},
        ]}],
    }))
    installer = tmp_path / "installer.sh"
    installer.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        + rollout.INSTALLER_BASE_LINE + "\n"
        + rollout.INSTALLER_VENV_LINE + "\n"
        + f'[[ "$1" == "--tag" && "$2" == "demo-v{version}" ]]\n'
        + f'asset="${{base#file://}}/$2/demo-{version}-py3-none-any.whl"\n'
        + 'expected=$(cut -d" " -f1 "$asset.sha256")\n'
        + 'actual=$(sha256sum "$asset" | cut -d" " -f1)\n'
        + '[[ "$actual" == "$expected" ]]\n'
        + '"$venv_prefix/bin/python" -m pip install "$asset"\n',
    )
    installer.chmod(0o755)
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(installer))
    venv = tmp_path / "target-venv"
    (venv / "bin").mkdir(parents=True)
    version_file = venv / "installed-version"
    version_file.write_text("1.0.0\n")
    python = venv / "bin/python"
    python.write_text(
        '#!/usr/bin/env bash\nset -euo pipefail\n'
        f'version_file={version_file}\n'
        f'if [[ "$1" == "-m" ]]; then echo "{version}" > "$version_file"; exit 0; fi\n'
        'cat "$version_file"\n'
    )
    python.chmod(0o755)
    project = _project(tmp_path, "internal")
    project.auto_install = {"after_build": (f"venv:{venv}",)}
    result = rollout.run_post_transaction(
        {"demo": project}, ["demo"], [wheel.parent.parent], {"demo": "build-1"},
        channel="internal", commit="a" * 40,
    )
    assert result[0]["status"] == "ok", result
    assert version_file.read_text().strip() == version
    evidence = json.loads((tmp_path / "demo/evidence/cmru-rollout/build-1.json").read_text())
    assert evidence["version"] == version
    assert evidence["local"]["status"] == "installed and verified"


def test_reference_hook_dry_run_never_contacts_host(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    evidence = tmp_path / "event.json"
    evidence.write_text(json.dumps({
        "name": "demo", "version": "1.2.3", "sha256": digest,
        "artifact_path": str(wheel), "channel": "internal", "tag": None,
    }))
    result = subprocess.run([
        str(HOOK), "--artifact", str(wheel), "--sha256", digest,
        "--name", "demo", "--version", "1.2.3", "--channel", "internal",
        "--evidence", str(evidence), "--dry-run",
    ], capture_output=True, text=True, env={**os.environ, "HOOK_ROLLOUT_HOSTS": "test-one test-two"})
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "DRY-RUN: host=test-one channel=internal transport=hx.sh cockpit=mdt-cockpit-runner",
        "DRY-RUN: host=test-two channel=internal transport=hx.sh cockpit=mdt-cockpit-runner",
    ]
    assert "ROLLOUT-TARGETS:" not in result.stdout


def test_remote_push_digest_refusal_precedes_pip(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("reference_rollout_hook", ROOT / "scripts/hooks/hook-install-artifact.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    result = subprocess.run(
        ["bash", "-c", module.REMOTE_INTERNAL, "rollout", "demo-1.2.3-py3-none-any.whl",
         "0" * 64, "1.2.3", "demo"],
        input=b"wrong bytes", capture_output=True,
    )
    assert result.returncode == 44
    assert b"expected=" + b"0" * 64 in result.stderr
    assert b"actual=" + hashlib.sha256(b"wrong bytes").hexdigest().encode() in result.stderr
    assert module.REMOTE_INTERNAL.index("digest-mismatch") < module.REMOTE_INTERNAL.index("-m pip install")


def test_reference_hook_sends_only_docker_exec_to_bare_host(tmp_path):
    import importlib.util
    import shlex
    spec = importlib.util.spec_from_file_location("reference_rollout_hook", ROOT / "scripts/hooks/hook-install-artifact.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    artifact = _wheel(tmp_path, "internal")
    args = SimpleNamespace(artifact=artifact, sha256="a" * 64, version="1.2.3", name="demo", channel="internal")
    command = module._remote_command(args, "", "https://example.invalid/releases")
    words = shlex.split(command)
    assert words[:5] == ["docker", "exec", "-i", "mdt-cockpit-runner", "bash"]
    assert words[5:8] == ["-c", module.REMOTE_INTERNAL, "rollout"]
    assert words[8:] == [artifact.name, "a" * 64, "1.2.3", "demo"]
    args.channel = "released"
    args.tag = "demo-v1.2.3"
    released = shlex.split(module._remote_command(args, "aW5zdGFsbGVy", "https://example.invalid/releases"))
    assert released[:4] == ["docker", "exec", "mdt-cockpit-runner", "bash"]
    assert released[4:7] == ["-c", module.REMOTE_RELEASED, "rollout"]
    assert released[7:] == [artifact.name, "a" * 64, "1.2.3", "demo", "demo-v1.2.3",
                           "https://example.invalid/releases", "aW5zdGFsbGVy"]


def test_cmru_has_no_remote_transport():
    source = ROOT / "cmru/src/cmru"
    text = "\n".join(path.read_text(encoding="utf-8") for path in source.glob("*.py"))
    assert "hx.sh" not in text
    assert '"ssh"' not in text and "'ssh'" not in text
    assert "CONTROLLER_REMOTE_GATE_HOSTS" not in text
    assert text.count("subprocess.run(argv, capture_output=True, text=True, check=False)") == 1


@pytest.mark.parametrize("problem,change", [
    ("manifest project", lambda manifest: manifest.update(project="other")),
    ("unsafe retained artifact directory", lambda manifest: manifest["artifacts"][0].update(directory="../dist")),
    ("unsafe retained artifact directory", lambda manifest: manifest["artifacts"][0].update(directory=3)),
    ("unsafe retained artifact directory", lambda manifest: manifest["artifacts"][0].update(directory=r"dist\evil")),
    ("unsafe retained artifact path", lambda manifest: manifest["artifacts"][0]["files"][0].update(path="../escape.whl")),
    ("unsafe retained artifact path", lambda manifest: manifest["artifacts"][0]["files"][0].update(path=None)),
    ("unsafe retained artifact path", lambda manifest: manifest["artifacts"][0]["files"][0].update(path=r"dist\evil.whl")),
    ("unsafe retained artifact path", lambda manifest: manifest["artifacts"][0]["files"][0].update(path="/escape.whl")),
    ("exactly one retained artifact", lambda manifest: manifest["artifacts"][0].update(files=[])),
    ("exactly one retained artifact", lambda manifest: manifest["artifacts"][0]["files"][0].update(path="notes.txt")),
    ("source commit", lambda manifest: manifest.update(source_commit="")),
])
def test_retained_manifest_refuses_unsafe_or_incomplete_inventory(tmp_path, problem, change):
    wheel = _wheel(tmp_path, "internal")
    manifest_path = wheel.parent.parent / "build.json"
    manifest = json.loads(manifest_path.read_text())
    change(manifest)
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(rollout.RolloutError, match=problem):
        rollout._retained_artifact(_project(tmp_path, "internal"), [wheel.parent.parent], "build-1", "internal")


def test_retained_artifact_refuses_wrong_root_missing_file_and_wrong_distribution(tmp_path):
    wheel = _wheel(tmp_path, "released")
    project = _project(tmp_path, "released")
    root = wheel.parent.parent
    with pytest.raises(rollout.RolloutError, match="expected one retained artifact root"):
        rollout._retained_artifact(project, [tmp_path], "demo-v1.2.3", "released")
    with pytest.raises(rollout.RolloutError, match="expected one retained artifact root"):
        rollout._retained_artifact(project, [root, root], "demo-v1.2.3", "released")
    wheel.unlink()
    with pytest.raises(rollout.RolloutError, match="retained artifact is missing"):
        rollout._retained_artifact(project, [root], "demo-v1.2.3", "released")
    wheel.write_bytes(b"retained wheel bytes")
    project.scm_dist = "other"
    with pytest.raises(rollout.RolloutError, match="configured distribution"):
        rollout._retained_artifact(project, [root], "demo-v1.2.3", "released")
    project.scm_dist = "demo"
    moved = root.with_name("moved")
    root.rename(moved)
    root.symlink_to(moved, target_is_directory=True)
    with pytest.raises(rollout.RolloutError, match="root is missing or unsafe"):
        rollout._retained_artifact(project, [root], "demo-v1.2.3", "released")


def test_retained_nonwheel_internal_version_and_bad_name(tmp_path):
    wheel = _wheel(tmp_path, "internal")
    root = wheel.parent.parent
    archive = wheel.with_name("demo-v1.2.3.tar.xz")
    wheel.rename(archive)
    manifest = json.loads((root / "build.json").read_text())
    entry = manifest["artifacts"][0]["files"][0]
    entry["path"] = archive.name
    (root / "build.json").write_text(json.dumps(manifest))
    project = _project(tmp_path, "internal")
    project.artifacts = ("tarball",)
    assert rollout._retained_artifact(project, [root], "build-1", "internal").version == "1.2.3"
    bad = archive.with_name("wrong.tar.xz")
    archive.rename(bad)
    entry["path"] = bad.name
    (root / "build.json").write_text(json.dumps(manifest))
    with pytest.raises(rollout.RolloutError, match="cannot read version"):
        rollout._retained_artifact(project, [root], "build-1", "internal")


def test_retained_release_coordinate_must_match_wheel(tmp_path):
    wheel = _wheel(tmp_path, "released")
    root = wheel.parent.parent
    manifest = json.loads((root / "release.json").read_text())
    entry = manifest["artifacts"][0]["files"][0]
    renamed = wheel.with_name("demo-2.0.0-py3-none-any.whl")
    wheel.rename(renamed)
    entry["path"] = renamed.name
    (root / "release.json").write_text(json.dumps(manifest))
    with pytest.raises(rollout.RolloutError, match="does not match retained wheel tag"):
        rollout._retained_artifact(_project(tmp_path, "released"), [root], "demo-v1.2.3", "released")


def test_evidence_fallback_paths_are_project_scoped(tmp_path):
    project = _project(tmp_path, "released")
    expected = tmp_path / "demo/evidence/cmru-rollout"
    assert rollout._fallback_evidence_path(project, [], "../bad").parent == expected
    assert rollout._fallback_evidence_path(project, [tmp_path / "demo/artifacts/other"], "demo-v1").parent == expected
    assert rollout._fallback_evidence_path(project, [tmp_path / "other/artifacts/demo-v1"], "demo-v1").parent == expected
    assert rollout._fallback_evidence_path(project, [tmp_path / "demo/logs/demo-v1"], "demo-v1").parent == expected
    assert rollout._fallback_evidence_path(project, [tmp_path / "demo/logs/cmru-release/demo-v1"], "demo-v1").parent == expected


def test_evidence_atomic_write_cleans_temporary_on_replace_failure(tmp_path, monkeypatch):
    destination = tmp_path / "evidence/event.json"
    def fail_replace(_source, _destination):
        raise OSError("read-only evidence")
    monkeypatch.setattr(rollout.os, "replace", fail_replace)
    with pytest.raises(OSError, match="read-only evidence"):
        rollout._write_evidence(destination, {"status": "ok"})
    assert list(destination.parent.iterdir()) == []


def test_local_probe_refuses_missing_python_and_failed_probe(tmp_path):
    venv = tmp_path / "venv"
    with pytest.raises(rollout.LocalInstallError, match="no executable Python"):
        rollout._installed_version(venv, "demo")
    python = venv / "bin/python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\necho probe-failed >&2\nexit 9\n")
    python.chmod(0o755)
    with pytest.raises(rollout.LocalInstallError, match="probe-failed"):
        rollout._installed_version(venv, "demo")


def test_installer_override_refuses_non_executable_file(tmp_path, monkeypatch):
    installer = tmp_path / "installer.sh"
    installer.write_text("#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(installer))
    with pytest.raises(rollout.LocalInstallError, match="CMRU_ROLLOUT_INSTALLER"):
        rollout._resolve_installer()


def test_local_installer_refuses_wrong_wheel_name_and_nonzero_script(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    retained = rollout._retained_artifact(_project(tmp_path, "internal"), [wheel.parent.parent], "build-1", "internal")
    installer = tmp_path / "installer.sh"
    installer.write_text("#!/bin/sh\n" + rollout.INSTALLER_BASE_LINE + "\n"
                         + rollout.INSTALLER_VENV_LINE + "\necho install-failed >&2\nexit 7\n")
    installer.chmod(0o755)
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(installer))
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: "1.0.0")
    wrong = rollout.RetainedArtifact(wheel.with_name("wrong-1.2.3-py3-none-any.whl"), retained.sha256,
                                     retained.version, retained.tag, retained.commit, retained.evidence_path)
    with pytest.raises(rollout.LocalInstallError, match="installer expects"):
        rollout._install_local("venv:/opt/mdt/venv", _project(tmp_path, "internal"), wrong)
    with pytest.raises(rollout.LocalInstallError, match="installer exit 7: install-failed"):
        rollout._install_local("venv:/opt/mdt/venv", _project(tmp_path, "internal"), retained)


def test_hook_spawn_error_is_reported_with_argv(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    hook = tmp_path / "hook.sh"
    hook.write_text("#!/bin/sh\n")
    hook.chmod(0o755)
    retained = rollout._retained_artifact(_project(tmp_path, "internal"), [wheel.parent.parent], "build-1", "internal")
    def fail_spawn(*_args, **_kwargs):
        raise OSError("exec denied")
    monkeypatch.setattr(rollout.subprocess, "run", fail_spawn)
    report = rollout._invoke_hook(f"dc-rollout:{hook}", _project(tmp_path, "internal"), retained, "internal")
    assert report["status"] == "DEGRADED"
    assert report["stderr_tail"] == "exec denied"
    assert report["argv"][-2:] == ["--evidence", str(retained.evidence_path)]


def test_rollout_evidence_failures_keep_transaction_degraded(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    root = wheel.parent.parent
    project = _project(tmp_path, "internal")
    assert rollout.run_post_transaction({"demo": project}, ["demo"], [root], {"demo": "build-1"},
                                        channel="internal", commit="a" * 40) == []
    project.remote_rollout = {"after_build": ("dc-rollout:/missing/hook",)}
    original_write = rollout._write_evidence
    def fail_write(_path, _data):
        raise OSError("disk full")
    monkeypatch.setattr(rollout, "_write_evidence", fail_write)
    missing = rollout.run_post_transaction({"demo": project}, ["demo"], [], {"demo": "build-1"},
                                            channel="internal", commit="a" * 40)
    assert missing[0]["status"] == "DEGRADED"
    assert "could not write evidence" in missing[0]["error"]
    before_hook = rollout.run_post_transaction({"demo": project}, ["demo"], [root], {"demo": "build-1"},
                                                channel="internal", commit="a" * 40)
    assert before_hook[0]["status"] == "DEGRADED"
    assert "could not write evidence" in before_hook[0]["error"]
    monkeypatch.setattr(rollout, "_write_evidence", original_write)
    calls = []
    def fail_second(path, data):
        calls.append(data.copy())
        if len(calls) == 2:
            raise OSError("update denied")
        original_write(path, data)
    monkeypatch.setattr(rollout, "_write_evidence", fail_second)
    after_hook = rollout.run_post_transaction({"demo": project}, ["demo"], [root], {"demo": "build-1"},
                                               channel="internal", commit="a" * 40)
    assert after_hook[0]["status"] == "DEGRADED"
    assert "could not update evidence" in after_hook[0]["error"]
    assert len(calls) == 2


def test_local_failure_and_evidence_failure_are_reported(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    root = wheel.parent.parent
    project = _project(tmp_path, "internal")
    project.auto_install = {"after_build": ("venv:/opt/mdt/venv",)}
    def fail_install(*_args):
        raise rollout.LocalInstallError("install refused")
    monkeypatch.setattr(rollout, "_install_local", fail_install)
    result = rollout.run_post_transaction({"demo": project}, ["demo"], [root], {"demo": "build-1"},
                                           channel="internal", commit="a" * 40)
    assert result[0]["status"] == "DEGRADED"
    assert "install refused" in result[0]["error"]
    def fail_write(*_args):
        raise OSError("disk full")
    monkeypatch.setattr(rollout, "_write_evidence", fail_write)
    result = rollout.run_post_transaction({"demo": project}, ["demo"], [root], {"demo": "build-1"},
                                           channel="internal", commit="a" * 40)
    assert result[0]["status"] == "DEGRADED"
    assert "could not write evidence" in result[0]["error"]


def test_current_local_version_still_runs_configured_remote_hook(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "internal")
    project = _project(tmp_path, "internal")
    project.auto_install = {"after_build": ("venv:/opt/mdt/venv",)}
    project.remote_rollout = {"after_build": ("dc-rollout:/missing/hook",)}
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: "1.2.3")
    outcome = rollout.run_post_transaction({"demo": project}, ["demo"], [wheel.parent.parent],
                                            {"demo": "build-1"}, channel="internal", commit="a" * 40)
    assert outcome[0]["status"] == "DEGRADED"
    evidence = json.loads((tmp_path / "demo/evidence/cmru-rollout/build-1.json").read_text())
    assert evidence["local"]["status"] == "already current"
    assert evidence["remote"]["status"] == "DEGRADED"
