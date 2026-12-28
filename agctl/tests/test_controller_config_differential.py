"""Differential check: the shell loader (lib.sh controller_load_config) vs the shadow TOML snapshot.

For every env key the key map classifies as a SETTING bound to a TOML leaf, load the shell
defaults + a fixture host file through the REAL lib.sh (bash) and compare the value the
shell ends with against the shadow snapshot's value for the same key, both with an empty
environment and with the fixture host override. Keys whose legacy consumer deliberately
differs are recorded in `KNOWN_DISCREPANCIES` with the reason, never skipped silently.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agctl import controller_config as cc
from agctl.config import ConfigError

REPO = Path(__file__).resolve().parents[2]
CONTROLLER_DIR = REPO / "scripts" / "controller"
LIB = CONTROLLER_DIR / "lib.sh"

# Legitimate old-path differences (REVIEW-2026-12-28b): the legacy consumer's own rule,
# not a defect of the shadow reader.
KNOWN_DISCREPANCIES = {
    # pi-impl.sh captures and restores the caller's PI_EXTRA_ARGS -- including an EXPLICITLY
    # EMPTY one -- after controller_load_config; the loader alone treats empty as inherit.
    "PI_EXTRA_ARGS": "empty=clear is enforced by pi-impl.sh's capture/restore, not by lib.sh",
    # pi-impl.sh restores a caller-set PI_RUN_MODE (even empty, refused later); lib.sh alone
    # treats empty as inherit. Also a derivation (role alias), not a setting.
    "PI_RUN_MODE": "caller empty is restored by pi-impl.sh; derivation alias of AGENT_ROLE",
    # `~` is expanded by the legacy loader at load time (`$HOME/.env.ai`); the shadow
    # snapshot keeps the `~` literal with its documented base (HOME) and a consumer expands.
    "CTL_SOURCE_FILES": "legacy loader expands ~/$HOME at load time; TOML keeps the literal with a documented base",
    # Host-owned facts with no shipped default are absent from the snapshot unless a host
    # supplies them; the shell loader has no value for them either, unless documented.
}


def _shell_load(host_dir: Path, env: dict[str, str] | None = None) -> dict[str, str]:
    """Source lib.sh in a clean bash and print `KEY<TAB>value` for every key of `.env.controller`."""

    script = f"""
set -u
. {LIB}
CONTROLLER_HOME={host_dir}
controller_load_config
for key in $(grep -E '^[A-Z_][A-Z0-9_]*=' {CONTROLLER_DIR}/.env.controller | cut -d= -f1); do
  if [[ -v $key ]]; then
    printf '%s\\t%s\\n' "$key" "${{!key}}"
  fi
done
"""
    clean_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(host_dir / "user")}
    if env:
        clean_env.update(env)
    done = subprocess.run(
        ["bash", "-c", script], env=clean_env, capture_output=True, text=True, timeout=30
    )
    assert done.returncode == 0, done.stderr
    out: dict[str, str] = {}
    # Values may contain newlines (ANSI-C): split on lines that start with KEY\t.
    current: str | None = None
    for line in done.stdout.splitlines():
        if "\t" in line:
            key, _, value = line.partition("\t")
            if key and key.isupper():
                current = key
                out[key] = value
                continue
        if current is not None:
            out[current] += "\n" + line
    return out


def _snapshot_env_value(snap: cc.Snapshot, entry: cc.KeyEntry) -> str | None:
    item = snap.by_env(entry.env)
    if item is None or item.value is None:
        return None
    value = item.value
    if isinstance(value, list):
        separator = "\n" if entry.sep == "newline" else " "
        return separator.join(str(part) for part in value)
    if isinstance(value, bool):
        # The boolean vocabulary the shell accepts is not canonical ('on' / '1' / true):
        # the loader keeps the host text verbatim; compare normalized truthiness.
        return "1" if value else "0"
    return str(value)


def _normalize(key: str, value: str) -> str:
    if key in {"PI_LIVE", "CONTROLLER_HOST_API_CHECK_REQUIRED", "CONTROLLER_OD_PREFER_EXPIRING"}:
        return "1" if value.strip().lower() in ("1", "on", "true", "yes") else "0"
    return value.strip()


def _differential(host_dir: Path, host_toml: str | None, env: dict[str, str] | None = None):
    host_dir.mkdir(parents=True, exist_ok=True)
    (host_dir / "user").mkdir(exist_ok=True)
    if host_toml is not None:
        live = host_dir / "user" / ".config" / "agctl"
        live.mkdir(parents=True, exist_ok=True)
        (live / "controller.toml").write_text(host_toml, encoding="utf-8")
        (host_dir / ".env.controller.local").write_text(
            _host_toml_to_shell(host_toml), encoding="utf-8"
        )
    snap = cc.snapshot(
        env={
            "HOME": str(host_dir / "user"),
            "CONTROLLER_HOME": str(host_dir),
            **(env or {}),
        },
        base=host_dir,
    )
    shell = _shell_load(host_dir, env)
    discrepancies: dict[str, tuple[str | None, str | None]] = {}
    km = cc.load_key_map()
    for entry in km.entries:
        if entry.klass != cc.CLASS_SETTING or entry.origin != "shipped":
            continue
        expected = _snapshot_env_value(snap, entry)
        actual = shell.get(entry.env)
        if expected is None and actual is None:
            continue
        if expected is None or actual is None:
            discrepancies[entry.env] = (expected, actual)
            continue
        if _normalize(entry.env, expected) != _normalize(entry.env, actual):
            discrepancies[entry.env] = (expected, actual)
    return discrepancies, snap, shell


def _host_toml_to_shell(toml_text: str) -> str:
    """Minimal fixture converter for the two keys used below (not a general importer)."""

    lines = []
    for line in toml_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("pi_transport"):
            lines.append('PI_TRANSPORT="' + stripped.split("=", 1)[1].strip().strip('"') + '"')
        if stripped.startswith("idle_seconds"):
            lines.append("CTL_PANE_IDLE_SECONDS=" + stripped.split("=", 1)[1].strip())
    return "\n".join(lines) + "\n"


def test_defaults_agree_between_the_shell_loader_and_the_shadow_snapshot(tmp_path):
    (tmp_path / "nolive").mkdir()
    discrepancies, _snap, _shell = _differential(tmp_path / "h", None)
    unexplained = {k: v for k, v in discrepancies.items() if k not in KNOWN_DISCREPANCIES}
    assert not unexplained, f"shell/snapshot disagree on keys with no recorded reason: {unexplained}"


def test_host_override_agrees_between_the_shell_loader_and_the_shadow_snapshot(tmp_path):
    host = "schema_version = 1\n[transport]\npi_transport = \"print\"\n[pane]\nidle_seconds = 99\n"
    discrepancies, snap, shell = _differential(tmp_path / "h", host)
    assert shell["PI_TRANSPORT"] == "print" and snap.value("transport.pi_transport") == "print"
    assert shell["CTL_PANE_IDLE_SECONDS"] == "99" and snap.value("pane.idle_seconds") == 99
    unexplained = {k: v for k, v in discrepancies.items() if k not in KNOWN_DISCREPANCIES}
    assert not unexplained, f"shell/snapshot disagree on keys with no recorded reason: {unexplained}"


def test_caller_empty_inherit_and_clear_difference_is_documented(tmp_path):
    # The empty=clear key is projected CLEARED by the shadow reader while the bare lib.sh
    # loader falls through (its consumer restores it after the load) -- a known difference.
    (tmp_path / "nolive").mkdir()
    discrepancies, _snap, _shell = _differential(
        tmp_path / "h", None, env={"PI_EXTRA_ARGS": "", "PI_TRANSPORT": ""}
    )
    # PI_TRANSPORT (empty=inherit) must agree on the shipped default.
    assert "PI_TRANSPORT" not in discrepancies
    # PI_EXTRA_ARGS is a KNOWN difference: the shadow reader clears it; the bare loader falls
    # through and pi-impl.sh's capture/restore is what makes empty mean clear.
    unexplained = {k: v for k, v in discrepancies.items() if k not in KNOWN_DISCREPANCIES}
    assert not unexplained


def test_the_real_host_file_preview_never_raises_and_classifies(tmp_path):
    # A real host-shaped file (the committed example) can be previewed without a shell.
    example = CONTROLLER_DIR / ".env.controller.local.example"
    preview = cc.import_preview([("example", example)], env={"HOME": str(tmp_path)}, base=tmp_path)
    report = preview["files"][0]
    assert report["exists"] and report["readable"]
    classes = {row["class"] for row in report["assignments"]}
    assert classes <= {cc.CLASS_SETTING, cc.CLASS_DERIVATION, cc.CLASS_EXTERNAL, cc.CLASS_UNKNOWN}
    assert classes & {cc.CLASS_SETTING, cc.CLASS_DERIVATION}


# --- Node JSON projection (`controller-config-projection.mjs`) vs the Python snapshot ---------


PROJECTION_MODULE = CONTROLLER_DIR / "controller-config-projection.mjs"
AGCTL_SRC = REPO / "agctl" / "src"

_NODE_RUN = (
    "import { pathToFileURL } from 'node:url';\n"
    "const mod = await import(pathToFileURL(process.argv[1]).href);\n"
    "const { doc, origin } = mod.controllerConfigProjection();\n"
    "process.stdout.write(JSON.stringify({ doc, origin }));\n"
)

_NODE_EXPECT_ERROR = (
    "import { pathToFileURL } from 'node:url';\n"
    "try {\n"
    "  const mod = await import(pathToFileURL(process.argv[1]).href);\n"
    "  mod.controllerConfigProjection();\n"
    "  process.stdout.write('NO ERROR');\n"
    "  process.exit(0);\n"
    "} catch (error) {\n"
    "  process.stderr.write(String(error.message));\n"
    "  process.exit(3);\n"
    "}\n"
)

WATCHED = (
    "context.controller.force_tokens",
    "context.controller.force_grace_calls",
    "context.worker.soft_tokens",
    "context.worker.hard_tokens",
    "context.worker.step_tokens",
    "context.worker.window_reserve_tokens",
    "context.worker.hard_grace_calls",
    "context.worker.hard_max_blocked",
    "context.texts.how",
)


def _node_env(home: Path, xdg: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {"HOME": str(home), "XDG_CONFIG_HOME": str(xdg), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    env.update(extra or {})
    return env


def _node_projection(env: dict[str, str]) -> tuple[dict, str]:
    assert shutil.which("node"), "node is required for the Node projection differential (tester-unified ships it)"
    done = subprocess.run(
        ["node", "--input-type=module", "-e", _NODE_RUN, str(PROJECTION_MODULE)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    parsed = json.loads(done.stdout)
    return parsed["doc"], parsed["origin"]


def _node_refusal(env: dict[str, str]) -> tuple[int, str]:
    done = subprocess.run(
        ["node", "--input-type=module", "-e", _NODE_EXPECT_ERROR, str(PROJECTION_MODULE)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done.returncode, done.stderr


def _host_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "controller.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_node_projection_matches_the_python_snapshot_from_wheel_defaults(tmp_path):
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    home.mkdir()
    env = _node_env(tmp_path, xdg)
    doc, origin = _node_projection(env)
    snap = cc.snapshot(env={"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(xdg)}, base=tmp_path, warn=lambda _m: None)
    expected = cc.json_projection(snap)
    assert origin == f"producer {AGCTL_SRC}"
    assert doc == expected, "the Node JSON projection disagrees with agctl.controller_config.snapshot"
    for key in WATCHED:
        assert doc["fields"][key]["value"] == snap.value(key), key
    assert doc["fields"]["context.controller.force_tokens"]["value"] == 300000
    assert doc["fields"]["context.worker.soft_tokens"]["value"] == 220000
    assert doc["fields"]["context.texts.how"]["value"] == snap.value("context.texts.how")


def test_node_projection_agrees_with_the_python_snapshot_under_a_host_toml_override(tmp_path):
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    home.mkdir()
    host = _host_file(
        tmp_path,
        "schema_version = 1\n[context.controller]\nforce_tokens = 310000\nforce_grace_calls = 7\n"
        "[context.worker]\nsoft_tokens = 200000\nhard_tokens = 240000\n",
    )
    env = _node_env(tmp_path, xdg, {"AGCTL_CONTROLLER_TOML": str(host)})
    doc, origin = _node_projection(env)
    snap = cc.snapshot(
        env={"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(xdg), "AGCTL_CONTROLLER_TOML": str(host)},
        base=tmp_path,
        warn=lambda _m: None,
    )
    assert origin == f"producer {AGCTL_SRC}"
    assert doc == cc.json_projection(snap)
    assert doc["fields"]["context.controller.force_tokens"]["value"] == 310000
    assert doc["fields"]["context.controller.force_tokens"]["layer"] == "host"
    assert doc["fields"]["context.controller.force_grace_calls"]["value"] == 7
    assert doc["fields"]["context.worker.soft_tokens"]["value"] == 200000
    assert doc["fields"]["context.worker.hard_tokens"]["value"] == 240000
    for key in WATCHED:
        assert doc["fields"][key]["value"] == snap.value(key), key


def test_node_projection_env_override_wins_over_host_toml_and_matches_the_snapshot(tmp_path):
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    home.mkdir()
    host = _host_file(
        tmp_path,
        "schema_version = 1\n[transport]\npi_transport = \"rpc\"\n[context.controller]\nforce_tokens = 310000\n",
    )
    # A key the key map binds to an env name (`PI_TRANSPORT` -> transport.pi_transport): the
    # caller environment must beat the host file in Node exactly as it does in the snapshot.
    env = _node_env(tmp_path, xdg, {"AGCTL_CONTROLLER_TOML": str(host), "PI_TRANSPORT": "print"})
    doc, _origin = _node_projection(env)
    snap = cc.snapshot(
        env={
            "HOME": str(tmp_path),
            "XDG_CONFIG_HOME": str(xdg),
            "AGCTL_CONTROLLER_TOML": str(host),
            "PI_TRANSPORT": "print",
        },
        base=tmp_path,
        warn=lambda _m: None,
    )
    assert doc == cc.json_projection(snap)
    assert doc["fields"]["transport.pi_transport"]["value"] == "print"
    assert doc["fields"]["transport.pi_transport"]["layer"] == "env"
    assert doc["fields"]["context.controller.force_tokens"]["value"] == 310000


def test_node_projection_uses_the_agctl_controller_config_json_override_file(tmp_path):
    source_env = {"HOME": str(tmp_path / "source-home"), "XDG_CONFIG_HOME": str(tmp_path / "source-xdg")}
    snap = cc.snapshot(env=source_env, base=tmp_path, warn=lambda _m: None)
    doc_file = tmp_path / "pinned-projection.json"
    doc_file.write_text(json.dumps(cc.json_projection(snap)), encoding="utf-8")
    # A DIFFERENT empty HOME/XDG with no host file: the override file alone decides.
    env = _node_env(tmp_path / "other-home", tmp_path / "other-xdg", {"AGCTL_CONTROLLER_CONFIG_JSON": str(doc_file)})
    doc, origin = _node_projection(env)
    assert origin == str(doc_file)
    assert doc == cc.json_projection(snap)
    assert doc["fields"]["context.controller.force_tokens"]["value"] == snap.value("context.controller.force_tokens")
    assert doc["fields"]["context.texts.how"]["value"] == snap.value("context.texts.how")


def test_node_projection_refuses_a_malformed_override_with_the_schema_or_json_message(tmp_path):
    good = cc.json_projection(cc.snapshot(env={"HOME": str(tmp_path / "h"), "XDG_CONFIG_HOME": str(tmp_path / "x")}, base=tmp_path, warn=lambda _m: None))

    def _write(name: str, payload: str) -> Path:
        path = tmp_path / name
        path.write_text(payload, encoding="utf-8")
        return path

    invalid_json = _write("invalid.json", "{not json")
    wrong_schema = json.loads(json.dumps(good))
    wrong_schema["schema"] = "agctl-controller-config/2"
    wrong_schema_path = _write("wrong-schema.json", json.dumps(wrong_schema))
    wrong_version = json.loads(json.dumps(good))
    wrong_version["schema_version"] = 2
    wrong_version_path = _write("wrong-version.json", json.dumps(wrong_version))
    missing_fields = json.loads(json.dumps(good))
    del missing_fields["fields"]
    missing_fields_path = _write("missing-fields.json", json.dumps(missing_fields))

    for path, pattern in (
        (invalid_json, "is not valid JSON"),
        (wrong_schema_path, "expected agctl-controller-config/1 version 1"),
        (wrong_version_path, "expected agctl-controller-config/1 version 1"),
        (missing_fields_path, "has no fields object"),
    ):
        env = _node_env(tmp_path / "home", tmp_path / "xdg", {"AGCTL_CONTROLLER_CONFIG_JSON": str(path)})
        code, err = _node_refusal(env)
        assert code == 3 and pattern in err, f"{path.name}: exit {code} {err!r}"
        assert "NO ERROR" not in err

    absent = _node_env(tmp_path / "home", tmp_path / "xdg", {"AGCTL_CONTROLLER_CONFIG_JSON": str(tmp_path / "absent.json")})
    code, err = _node_refusal(absent)
    assert code == 3 and "cannot read" in err and "absent.json" in err


def test_node_projection_refuses_when_the_python_producer_refuses_a_bad_host_toml(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    host = _host_file(tmp_path, "schema_version = 2\n")
    env = _node_env(tmp_path, tmp_path / "xdg", {"AGCTL_CONTROLLER_TOML": str(host)})
    code, err = _node_refusal(env)
    assert code == 3 and "producer at" in err and "schema_version" in err
    assert "NO ERROR" not in err


def test_the_node_bootstrap_one_liner_agrees_with_json_projection_of_snapshot(tmp_path):
    bootstrap = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from agctl.controller_config_main import main; "
        "raise SystemExit(main(sys.argv[2:], sys.stdout))"
    )
    env = {"HOME": str(tmp_path / "h"), "XDG_CONFIG_HOME": str(tmp_path / "x"), "PATH": "/usr/bin:/bin"}
    done = subprocess.run(
        [sys.executable, "-I", "-c", bootstrap, str(AGCTL_SRC)], env=env, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    assert done.stderr == ""
    doc = json.loads(done.stdout)
    snap = cc.snapshot(
        env={"HOME": str(tmp_path / "h"), "XDG_CONFIG_HOME": str(tmp_path / "x")},
        base=tmp_path,
        warn=lambda _m: None,
    )
    assert doc == cc.json_projection(snap)
    for key in WATCHED:
        assert doc["fields"][key]["value"] == snap.value(key), key


def test_python_refuses_what_the_node_projection_also_refuses(tmp_path):
    # (d) Mirrors only the PYTHON-side refusals: the TOML-shadows-legacy warning/no-merge
    # is lib.sh's and is covered by test-controller-config.sh.
    for name, text, pattern in (
        ("unknown-table", "schema_version = 1\n[nope]\nx = 1\n", "unknown key"),
        ("unknown-key", "schema_version = 1\n[context.controller]\nnot_a_key = 1\n", "unknown key"),
        ("bad-version", "schema_version = 2\n", "schema_version is required and must be 1"),
        ("malformed", "schema_version = 1\n[[[bad\n", "cannot be read as TOML"),
    ):
        host = _host_file(tmp_path, text)
        with pytest.raises(ConfigError, match=pattern):
            cc.snapshot(
                env={"HOME": str(tmp_path / "h"), "XDG_CONFIG_HOME": str(tmp_path / "x"), "AGCTL_CONTROLLER_TOML": str(host)},
                base=tmp_path,
                warn=lambda _m: None,
            )
    missing = tmp_path / "absent.toml"
    with pytest.raises(ConfigError, match="does not exist"):
        cc.snapshot(
            env={"HOME": str(tmp_path / "h"), "AGCTL_CONTROLLER_TOML": str(missing)},
            base=tmp_path,
            warn=lambda _m: None,
        )
