"""Runner progress_paths seam and the real watchdog acceptance for KI-253."""

from __future__ import annotations

import sys

import pytest

from cmru import cli, runner
from cmru.errors import StepFailed


def _project_config(root):
    config = root / "cmru.toml"
    config.write_text(
        """schema_version = 1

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

[env]
PROJECT_ENV = "project"

[project]
id = "demo"
description = "demo"
prefix = "demo-v"
template_revision = 5
artifacts = ["wheel"]

[project.version]
strategy = "scm"
bump = "conventional"

[project.release]
git_tag = false
build_step = "build"

[steps.run-tests]
quiet = true
commands = [{ label = "test", argv = ["true"], cwd = "." }]

[steps.build]
quiet = true
commands = [{ label = "build", argv = ["true"], cwd = "." }]

[steps.push]
quiet = true
commands = [{ label = "push", argv = ["true"], cwd = "." }]
""",
        encoding="utf-8",
    )
    return config


def _load(config):
    return cli.load_config(config)


@pytest.mark.parametrize(
    "bad_value",
    ['"not-a-list"', '[""]', '[1]', '["ok", ""]'],
)
def test_step_progress_paths_refuse_invalid_values(tmp_path, capsys, bad_value):
    config = _project_config(tmp_path)
    text = config.read_text(encoding="utf-8")
    config.write_text(
        text.replace(
            "[steps.build]\nquiet = true\n",
            f"[steps.build]\nquiet = true\nprogress_paths = {bad_value}\n",
            1,
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as refused:
        cli.load_forge_config(config)
    assert refused.value.code == 2
    assert "steps.build.progress_paths must be a list of non-empty strings" in (
        capsys.readouterr().err
    )


def test_step_progress_paths_parse_as_declared_relative_paths(tmp_path):
    config = _project_config(tmp_path)
    text = config.read_text(encoding="utf-8")
    config.write_text(
        text.replace(
            "[steps.build]\nquiet = true\n",
            '[steps.build]\nquiet = true\nprogress_paths = [".assay/progress-release-gate.jsonl"]\n',
            1,
        ),
        encoding="utf-8",
    )
    project = _load(config)[1]["demo"]
    assert project.runner_steps["build"].progress_paths == (
        ".assay/progress-release-gate.jsonl",
    )


def test_direct_parse_step_refuses_invalid_progress_paths():
    raw = {
        "steps": {
            "build": {
                "quiet": True,
                "commands": [{"label": "build", "argv": ["true"], "cwd": "."}],
                "progress_paths": ["ok", ""],
            },
        },
    }
    with pytest.raises(
        ValueError, match="steps.build.progress_paths must be a list of non-empty strings",
    ):
        runner.parse_step(raw, "build")


def test_hung_step_with_a_static_declared_progress_path_is_still_killed(tmp_path):
    work = tmp_path / "work"
    (work / ".assay").mkdir(parents=True)
    (work / ".assay" / "progress-step.jsonl").write_text("static\n", encoding="utf-8")
    step = runner.StepConfig(
        name="build",
        commands=[{
            "label": "hung",
            "argv": [sys.executable, "-c", "import time; time.sleep(600)"],
            "cwd": "work",
        }],
        bake_set_prefix=None,
        bake_set_vars=[],
        no_cache_env=None,
        clean_dirs=[],
        required_env=[],
        login=None,
        step_env={},
        env_command=None,
        quiet=True,
        no_progress_timeout_seconds=1.0,
        progress_paths=(".assay/progress-step.jsonl",),
    )
    with pytest.raises(StepFailed) as failed:
        runner.execute_step(step, tmp_path, tmp_path / "logs")
    assert failed.value.returncode == 1


def test_declared_progress_path_growth_keeps_a_silent_step_alive(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    script = (
        "import time\n"
        "from pathlib import Path\n"
        "path = Path('.assay/progress-step.jsonl')\n"
        "path.parent.mkdir(parents=True, exist_ok=True)\n"
        "for index in range(10):\n"
        "    with path.open('a', encoding='utf-8') as stream:\n"
        "        stream.write(f'tick {index}\\n')\n"
        "        stream.flush()\n"
        "    time.sleep(0.4)\n"
        "with path.open('a', encoding='utf-8') as stream:\n"
        "    stream.write('done\\n')\n"
    )
    step = runner.StepConfig(
        name="build",
        commands=[{
            "label": "alive",
            "argv": [sys.executable, "-c", script],
            "cwd": "work",
        }],
        bake_set_prefix=None,
        bake_set_vars=[],
        no_cache_env=None,
        clean_dirs=[],
        required_env=[],
        login=None,
        step_env={},
        env_command=None,
        quiet=True,
        no_progress_timeout_seconds=2.0,
        progress_paths=(".assay/progress-step.jsonl",),
    )
    runner.execute_step(step, tmp_path, tmp_path / "logs")
    assert (work / ".assay" / "progress-step.jsonl").read_text(
        encoding="utf-8",
    ).endswith("done\n")


