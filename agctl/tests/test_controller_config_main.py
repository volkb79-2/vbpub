"""The stdlib-only Node projection entry (`agctl.controller_config_main`).

The entry asserts the ``agctl-controller-config/1`` schema, refuses a credential-shaped key name
and exits 2 on any refusal, so a Node consumer that checks the producer's exit status FIRST can
never read a malformed or refused projection as configuration.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest

from agctl import controller_config as cc
from agctl import controller_config_main as main_mod
from agctl.config import ConfigError


def _good_doc():
    return {
        "schema": cc.JSON_PROJECTION_SCHEMA,
        "schema_version": 1,
        "fields": {
            "context.controller.force_tokens": {"value": 300000, "present": True, "env": None},
            "transport.pi_transport": {"value": "print", "present": True, "env": "PI_TRANSPORT"},
        },
        "derivations": [{"key": "gate.run_gate_profile", "env": "RUN_GATE_PROFILE"}],
    }


def test_build_document_projects_the_typed_snapshot_with_its_schema(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    doc = main_mod.build_document(warn=lambda _m: None)
    assert doc["schema"] == cc.JSON_PROJECTION_SCHEMA == "agctl-controller-config/1"
    assert doc["schema_version"] == 1
    assert doc["fields"]["context.controller.force_tokens"]["value"] == 300000
    assert doc["fields"]["context.worker.soft_tokens"]["value"] == 220000
    assert isinstance(doc["fields"]["context.texts.how"]["value"], str)
    # No credential-shaped env name is projected, and every field key is a schema key.
    flat = cc.flatten_schema()
    for key, item in doc["fields"].items():
        assert key in flat or key.startswith("context.keepalive.observed.")
        assert item["env"] is None or not cc.is_secret_name(item["env"])
    for derivation in doc["derivations"]:
        assert not any(cc.is_secret_name(part) for part in derivation["env"].split("/"))


def test_build_document_reflects_a_host_override_read_from_the_environment(tmp_path):
    host = tmp_path / "controller.toml"
    host.write_text(
        "schema_version = 1\n[context.controller]\nforce_tokens = 310000\n", encoding="utf-8"
    )
    doc = main_mod.build_document(
        env={"HOME": str(tmp_path), "AGCTL_CONTROLLER_TOML": str(host)}, warn=lambda _m: None
    )
    field = doc["fields"]["context.controller.force_tokens"]
    assert field["value"] == 310000 and field["layer"] == "host"


@pytest.mark.parametrize(
    ("mutation", "pattern"),
    [
        (lambda doc: doc.update(schema="agctl-controller-config/2"), "expected schema"),
        (lambda doc: doc.update(schema_version=2), "expected schema"),
        (
            lambda doc: doc["fields"].update({"credential.api_token": {"value": "x", "env": None}}),
            "is not a schema key",
        ),
        (
            lambda doc: doc["fields"]["transport.pi_transport"].update({"env": "MY_SECRET_API_KEY"}),
            "credential-shaped env name",
        ),
        (
            lambda doc: doc["derivations"][0].update({"env": "SOME_PASSWORD/VAR"}),
            "credential-shaped derivation env",
        ),
    ],
)
def test_build_document_refuses_a_mismatched_schema_or_a_credential_shaped_name(monkeypatch, mutation, pattern):
    def fake_json_projection(_snap):
        doc = _good_doc()
        mutation(doc)
        return doc

    monkeypatch.setattr(cc, "json_projection", fake_json_projection)
    with pytest.raises(ConfigError, match=pattern):
        main_mod.build_document(env={}, warn=lambda _m: None)


def test_main_prints_the_document_and_exits_zero(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    out = io.StringIO()
    assert main_mod.main([], out) == 0
    doc = json.loads(out.getvalue())
    assert doc["schema"] == cc.JSON_PROJECTION_SCHEMA and doc["schema_version"] == 1


def test_main_refuses_an_argument_and_a_config_error_with_exit_two(tmp_path, monkeypatch, capsys):
    out = io.StringIO()
    assert main_mod.main(["--format", "json"], out) == 2
    assert out.getvalue() == "" and "unexpected argument" in capsys.readouterr().err
    missing = tmp_path / "absent.toml"
    monkeypatch.setenv("AGCTL_CONTROLLER_TOML", str(missing))
    assert main_mod.main([], out) == 2
    assert out.getvalue() == "" and "does not exist" in capsys.readouterr().err


def test_the_bootstrap_one_node_spawns_emits_the_document_from_a_clean_env(tmp_path):
    # The exact invocation Node uses: `python3 -I -c <bootstrap> <agctl_src>`. -I ignores
    # PYTHONPATH, so only the bootstrap's sys.path insert can reach the checkout's agctl.
    src = str(cc.Path(__file__).resolve().parents[1] / "src")
    bootstrap = (
        "import sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from agctl.controller_config_main import main\n"
        "raise SystemExit(main(sys.argv[2:], sys.stdout))\n"
    )
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    done = subprocess.run(
        [sys.executable, "-I", "-c", bootstrap, src], env=env, capture_output=True, text=True, timeout=30
    )
    assert done.returncode == 0, done.stderr
    assert done.stderr == "", "a default-host projection must warn on stderr only for a real warning"
    doc = json.loads(done.stdout)
    assert doc["schema"] == cc.JSON_PROJECTION_SCHEMA and doc["schema_version"] == 1
    assert doc["fields"]["context.controller.force_tokens"]["value"] == 300000
    assert doc["fields"]["context.worker.soft_tokens"]["value"] == 220000


def test_the_module_entry_point_runs_as_main_through_runpy(tmp_path, monkeypatch, capsys):
    # The `if __name__ == "__main__"` guard is executed IN PROCESS (like test_cli_entry's
    # agctl.__main__ arm) so coverage sees it; sys.argv is the script name only.
    import runpy

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("AGCTL_CONTROLLER_TOML", raising=False)
    monkeypatch.setattr(sys, "argv", ["controller_config_main"])
    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("agctl.controller_config_main", run_name="__main__")
    assert stopped.value.code == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["schema"] == cc.JSON_PROJECTION_SCHEMA and doc["schema_version"] == 1
