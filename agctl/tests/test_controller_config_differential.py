"""Differential check: the shell loader (lib.sh controller_load_config) vs the shadow TOML snapshot.

For every env key the key map classifies as a SETTING bound to a TOML leaf, load the shell
defaults + a fixture host file through the REAL lib.sh (bash) and compare the value the
shell ends with against the shadow snapshot's value for the same key, both with an empty
environment and with the fixture host override. Keys whose legacy consumer deliberately
differs are recorded in `KNOWN_DISCREPANCIES` with the reason, never skipped silently.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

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
