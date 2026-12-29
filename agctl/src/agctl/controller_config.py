"""The controller's configuration reader — the live evaluator since 2026-12-29 (Step 6).

Design authority: `agctl/docs/reviews/REVIEW-2026-12-28b-holistic-architecture.md`
("One evaluator with named schemas") and `REVIEW-2026-12-28-holistic-controller-config.md`.

One evaluator owns controller settings: the wheel ships `controller.defaults.toml`; one
host override (`~/.config/agctl/controller.toml`, or an explicit `AGCTL_CONTROLLER_TOML`)
overlays it BY TYPED KEY; the caller's environment (its documented key names) overrides
that; selected CLI overrides override everything. `agctl.toml` stays strict and unchanged
for agctl's own settings; provider, account, route and model FACTS stay in their own
registries (a controller choice names a route id, never a model id).

Since 2026-12-29 the shell launchers read this typed snapshot through `lib.sh`
(`controller_config_source` defaults to `toml`; the legacy host file
`$CONTROLLER_HOME/.env.controller.local` is read ONLY under the rollback
`AGCTL_CONTROLLER_CONFIG_LEGACY=1`). Before that the module was the shadow view (step 1 of
the config migration). This module is read-only: it validates, reports provenance, previews
the legacy host file and projects a typed snapshot for the bash/node consumers.

Rules the module keeps:
* The schema is CLOSED: unknown tables or keys refuse, naming the file and the key; a
  missing or mismatched `schema_version` refuses.
* Every effective value carries its layer (`wheel`/`host`/`env`/`cli`), the source path
  or environment variable that supplied it, and the derivation that owns it when no
  layer does.
* A missing value, an empty caller value that means INHERIT (falls through to the next
  layer), and an empty caller value that means CLEAR are distinct facts; the per-key rule
  lives in the checked-in key map (`controller-key-map.toml`), not in this code.
* Secrets never enter the snapshot, a diagnostic or an argv: credential-shaped names are
  refused from the schema and redacted in the legacy preview.
* `@source` notes are migration traceability kept in the key map; runtime provenance is
  the layer/source above and is reported separately.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from . import config as ag_config
from .config import ConfigError

CONTROLLER_NAME = "controller.toml"
CONTROLLER_EXPLICIT_VAR = "AGCTL_CONTROLLER_TOML"
DEFAULTS_NAME = "controller.defaults.toml"
KEY_MAP_NAME = "controller-key-map.toml"
SCHEMA_VERSION = 1
KEY_MAP_SCHEMA_VERSION = 1
JSON_PROJECTION_SCHEMA = "agctl-controller-config/1"

LAYER_CLI = "cli"
LAYER_ENV = "env"
LAYER_HOST = "host"
LAYER_WHEEL = "wheel"
LAYER_MISSING = "missing"
LAYER_ORDER = (LAYER_CLI, LAYER_ENV, LAYER_HOST, LAYER_WHEEL)

EMPTY_INHERIT = "inherit"
EMPTY_CLEAR = "clear"

CLASS_SETTING = "setting"
CLASS_DERIVATION = "derivation"
CLASS_EXTERNAL = "external"
CLASS_SECRET = "secret"
CLASS_UNKNOWN = "unknown"

# --- the closed schema ---------------------------------------------------------------
# A leaf is a kind string, or ("enum", allowed...). A table is a dict of children.
# Tables marked open (`("open", {leaf: kind})`) are keyed by a provider then a model id;
# their entries are validated leaf by leaf and merged per key on overlay.

INT = "int+"       # positive integer (bool is refused)
INT0 = "int0"      # non-negative integer
BOOL = "bool"
STR = "str"        # non-empty string
LIST = "list+"     # non-empty list of non-empty strings
ARGV = "argv"      # list of non-empty strings; may be empty
TEXT = "text"      # any string, byte-exact (multiline allowed)
ROUTE = "route"    # a non-empty string naming a route id in routes.toml

KEEPALIVE_ENTRY = {
    "observed_safe_ping_age_seconds": INT,
    "response_anchor_margin_seconds": INT0,
    "window_seconds": INT,
}

SCHEMA: dict[str, Any] = {
    "pane": {
        "shell_commands": LIST,
        "exit_shell": STR,
        "idle_seconds": INT,
        "poll_seconds": INT,
        "claude_ready_seconds": INT,
        "codex_ready_seconds": INT,
        "startup_timeout_seconds": INT,
    },
    "transport": {
        "pi_transport": ("enum", "rpc", "print"),
        "pi_pidns": ("enum", "on", "off"),
        "codex_sent_seconds": INT,
    },
    "relaunch": {
        "idle_tries": INT,
        "poll_seconds": INT,
        "dead_tries": INT,
        "exit_tries": INT,
    },
    "launch": {
        "controller_route": ROUTE,
        "pi_bin": STR,
        "opencode_command": STR,
        "extract_bin": STR,
        "claude_job_label": STR,
    },
    "dispatch": {
        "role": ("enum", "implementer", "reviewer", "series-reviewer"),
        "extra_args": ARGV,
        "claude_job_effort": STR,
        "claude_review_effort": STR,
        "run_force": INT0,
        "empty_retry_limit": INT0,
        "live": BOOL,
        "live_interval_seconds": INT,
        "review_max_seconds": INT,
        "review_max_stream_bytes": INT,
        "review_poll_seconds": INT,
        "review_kill_wait_seconds": INT,
        "job_start_timeout_ms": INT,
    },
    "messaging": {
        "send_from": STR,
        "max_send_bytes": INT,
        "max_message_bytes": INT,
        "send_limit": INT,
        "inbound_limit": INT,
        "loop_window_seconds": INT,
        "poll_ms": INT,
        "run_ctl_from": STR,
    },
    "monitors": {
        "max_count": INT,
        "max_seconds": INT,
        "max_command_chars": INT,
        "max_line_bytes": INT,
        "batch_lines": INT,
        "rate_per_minute": INT,
        "max_queued_lines": INT,
        "flush_ms": INT,
        "ready_timeout_ms": INT,
    },
    "wakeups": {"min_seconds": INT, "max_seconds": INT, "max_count": INT},
    "paths": {"source_files": LIST},
    "status": {
        "base_ref": STR,
        "stall_seconds": INT,
        "hung_tool_seconds": INT,
        "resume_max_age_minutes": INT,
    },
    "gate": {
        "psi_wait_seconds": INT,
        # HOST FACTS: no shipped value; a host supplies them (or the named derivation).
        "slots": ("host", INT),
        "lock": ("host", STR),
        "lock2": ("host", STR),
        "lock_dir": ("host", STR),
        "remote": {
            "python": STR,
            "slots": INT,
            "budget_mb": INT,
            "cpus": INT,
            "heartbeat_seconds": INT,
            "heartbeat_stall_reads": INT,
            "heartbeat_max_reads": INT,
            "slot_wait_seconds": INT,
            "dry_hold": INT0,
            "gate_py_ref": STR,
            "repo_name": STR,
            "wait_psi": INT,
            "api_check_required": BOOL,
        },
    },
    "release": {"psi_limit": INT, "psi_poll_seconds": INT, "buildx_builder": STR},
    "dev": {"host": STR, "wait_seconds": INT},
    "opendesign": {"prefer_expiring": BOOL},
    "context": {
        "worker": {
            "soft_tokens": INT,
            "hard_tokens": INT,
            "step_tokens": INT,
            "window_reserve_tokens": INT,
            "hard_grace_calls": INT,
            "hard_max_blocked": INT,
        },
        "controller": {
            "inform_tokens": INT,
            "urge_tokens": INT,
            "force_tokens": INT,
            "force_grace_calls": INT0,
            "compact_at_tokens": INT,
            "note_every_calls": INT,
            "compact_hint_percent": INT,
            "arm_tokens": INT,
            "agent_soft_tokens": INT,
            "estate_batch_seconds": INT,
            "pressure_step_tokens": INT,
            "note_step_tokens": INT,
            "compaction_readback_requirement": TEXT,
        },
        "texts": {
            "status": TEXT,
            "soft": TEXT,
            "soft_repeat": TEXT,
            "hard": TEXT,
            "compacted": TEXT,
            "blocked": TEXT,
            "blocked_repeat": TEXT,
            "how": TEXT,
        },
        "keepalive": {"observed": ("open", KEEPALIVE_ENTRY)},
    },
    "readback": {
        "budget_tokens": INT,
        "tail_prose_tokens": INT,
        "timeout_seconds": INT,
        "max_timeout_seconds": INT,
        "resume": {
            "total": INT0,
            "caps": {
                "prime": INT,
                "plan": INT,
                "block": INT,
                "block_extra": INT,
                "updates": INT,
                "decisions": INT,
                "git": INT,
                "state": INT,
                "successor": INT,
                "decision_file": INT,
            },
        },
    },
}

# Derivations: settings whose value is owned (derived or validated) elsewhere and is NOT
# a key of controller.toml. Reported in every snapshot so "absent from the schema" is an
# explicit fact, not a silence.
DERIVATIONS: tuple[tuple[str, str, str, str], ...] = (
    (
        "gate.run_gate_profile",
        "RUN_GATE_PROFILE",
        "gate-run.sh (accessor controller_run_gate_profile_default -> off)",
        "chain-run.sh passes the environment untouched; a committed value would shadow the owner",
    ),
    (
        "context.worker.e021_thresholds",
        "E021_SOFT/E021_HARD",
        "caller overrides of context.worker.soft_tokens/hard_tokens",
        "defaults are the TOML keys; the launcher validates an override at launch",
    ),
    (
        "launch.codex_route_derivations",
        "CODEX_MODEL/CODEX_EFFORT/CODEX_AUTO_CONTINUE",
        "codex-impl.sh, per selected CODEX_ROUTE",
        "a flat value would override the route's own table",
    ),
    (
        "dispatch.role_alias",
        "CODEX_RUN_MODE/CLAUDE_JOB_ROLE/PI_RUN_MODE",
        "one-release alias of dispatch.role (AGENT_ROLE)",
        "a caller value naming a different role is refused; a shipped alias never conflicts",
    ),
)

_SECRET_NAME_RE = re.compile(
    r"(TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|CREDENTIAL|PRIVATE_KEY|AUTH_KEY)", re.IGNORECASE
)
_NUL_RE = re.compile("\x00")


def is_secret_name(name: str) -> bool:
    """Whether a configuration key name is credential-shaped (its value never leaves its store)."""

    return bool(_SECRET_NAME_RE.search(name))


def _leaf_kind(spec: Any) -> tuple[str, bool, tuple[str, ...]]:
    """(kind, host_fact, enum values) for one schema leaf spec."""

    if isinstance(spec, tuple) and spec and spec[0] == "host":
        return spec[1], True, ()
    if isinstance(spec, tuple) and spec and spec[0] == "enum":
        return "enum", False, tuple(spec[1:])
    return str(spec), False, ()


def flatten_schema(schema: Mapping[str, Any] | None = None, prefix: str = "") -> dict[str, Any]:
    """Dotted leaf path -> leaf spec; `("open", ...)` maps are recorded as their prefix."""

    table = SCHEMA if schema is None else schema
    out: dict[str, Any] = {}
    for name, spec in table.items():
        dotted = f"{prefix}.{name}" if prefix else name
        if isinstance(spec, dict):
            out.update(flatten_schema(spec, dotted))
        elif isinstance(spec, tuple) and spec and spec[0] == "open":
            out[dotted] = spec
        else:
            out[dotted] = spec
    return out


def _check_leaf(kind: str, values: tuple[str, ...], value: Any, path: Path, key: str) -> Any:
    if kind == INT or kind == INT0:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"{path}: {key} must be an integer, found {value!r}")
        if kind == INT and value <= 0:
            raise ConfigError(f"{path}: {key} must be a positive integer, found {value!r}")
        if kind == INT0 and value < 0:
            raise ConfigError(f"{path}: {key} must be a non-negative integer, found {value!r}")
        return value
    if kind == BOOL:
        if not isinstance(value, bool):
            raise ConfigError(f"{path}: {key} must be a boolean, found {value!r}")
        return value
    if kind in (STR, ROUTE, TEXT):
        if not isinstance(value, str):
            raise ConfigError(f"{path}: {key} must be a string, found {value!r}")
        if kind != TEXT and not value.strip():
            raise ConfigError(f"{path}: {key} must be a non-empty string")
        if _NUL_RE.search(value):
            raise ConfigError(f"{path}: {key} contains a NUL byte, which no projection can carry")
        return value
    if kind in (LIST, ARGV):
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item.strip() and not _NUL_RE.search(item) for item in value
        ):
            raise ConfigError(f"{path}: {key} must be a list of non-empty strings")
        if kind == LIST and not value:
            raise ConfigError(f"{path}: {key} must be a non-empty list")
        return list(value)
    if kind == "enum":
        if value not in values:
            raise ConfigError(
                f"{path}: {key} must be one of {', '.join(values)}, found {value!r}"
            )
        return value
    raise ConfigError(f"{path}: {key} has an unknown schema kind {kind!r}")  # pragma: no cover - schema constant


def _validate_table(
    raw: Mapping[str, Any],
    table: Mapping[str, Any],
    path: Path,
    label: str,
    *,
    complete: bool,
    out: dict[str, Any],
    prefix: str = "",
) -> None:
    unknown = sorted(set(raw) - set(table))
    if unknown:
        raise ConfigError(
            f"{path}: {'[' + label + '] ' if label else ''}names unknown key(s): {', '.join(unknown)}"
        )
    for name, spec in table.items():
        dotted = f"{prefix}.{name}" if prefix else name
        key_label = f"{label}.{name}" if label else name
        if isinstance(spec, dict):
            if name not in raw:
                if complete:
                    raise ConfigError(f"{path}: [{key_label}] is required by the schema")
                continue
            body = raw[name]
            if not isinstance(body, dict):
                raise ConfigError(f"{path}: [{key_label}] must be a table")
            _validate_table(body, spec, path, key_label, complete=complete, out=out, prefix=dotted)
            continue
        if isinstance(spec, tuple) and spec and spec[0] == "open":
            entry_spec = spec[1]
            if name not in raw:
                if complete:
                    raise ConfigError(f"{path}: [{key_label}] is required by the schema")
                continue
            body = raw[name]
            if not isinstance(body, dict):
                raise ConfigError(f"{path}: [{key_label}] must be a table")
            for provider, models in body.items():
                if not isinstance(provider, str) or not provider.strip():
                    raise ConfigError(f"{path}: {key_label} provider id must be a non-empty string")
                if not isinstance(models, dict):
                    raise ConfigError(f"{path}: {key_label}.{provider} must be a table")
                for model, entry in models.items():
                    entry_label = f"{key_label}.{provider}.{model}"
                    if not isinstance(entry, dict):
                        raise ConfigError(f"{path}: {entry_label} must be a table")
                    _validate_table(
                        entry,
                        entry_spec,
                        path,
                        entry_label,
                        complete=complete,
                        out=out,
                        prefix=f"{dotted}.{provider}.{model}",
                    )
            continue
        kind, host_fact, values = _leaf_kind(spec)
        if name not in raw:
            if complete and not host_fact:
                raise ConfigError(f"{path}: {key_label} is required by the schema")
            continue
        out[dotted] = _check_leaf(kind, values, raw[name], path, key_label)


def validate_document(
    document: Mapping[str, Any], path: Path, *, complete: bool
) -> dict[str, Any]:
    """Validate one controller TOML document; return its flat dotted leaf map."""

    if not isinstance(document, dict):
        raise ConfigError(f"{path}: the document must be a TOML table")
    version = document.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version != SCHEMA_VERSION:
        raise ConfigError(
            f"{path}: schema_version is required and must be {SCHEMA_VERSION}, found {version!r}"
        )
    unknown_top = sorted(set(document) - {"schema_version"} - set(SCHEMA))
    if unknown_top:
        raise ConfigError(f"{path}: top level names unknown key(s): {', '.join(unknown_top)}")
    leaves: dict[str, Any] = {}
    body = {key: value for key, value in document.items() if key != "schema_version"}
    _validate_table(body, SCHEMA, path, "", complete=complete, out=leaves)
    return leaves


def _leaf_spec(dotted: str) -> tuple[str, tuple[str, ...]]:
    flat = flatten_schema()
    spec = flat[dotted]
    kind, _host, values = _leaf_kind(spec)
    return kind, values


# --- the key map: env key <-> TOML key, classification, empty rule, @source ---------------


@dataclass(frozen=True)
class KeyEntry:
    env: str
    toml: str | None
    klass: str
    empty: str
    origin: str
    sep: str | None = None
    owner: str | None = None
    source: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class KeyMap:
    path: Path
    entries: tuple[KeyEntry, ...]

    def by_env(self, env: str) -> KeyEntry | None:
        for entry in self.entries:
            if entry.env == env:
                return entry
        return None

    def by_toml(self, toml: str) -> KeyEntry | None:
        for entry in self.entries:
            if entry.toml == toml:
                return entry
        return None

    def env_bindings(self) -> dict[str, KeyEntry]:
        return {entry.toml: entry for entry in self.entries if entry.toml and entry.klass == CLASS_SETTING}


def key_map_path() -> Path:
    return ag_config.PACKAGE_DIR / KEY_MAP_NAME


def load_key_map(path: Path | None = None) -> KeyMap:
    target = key_map_path() if path is None else path
    if not target.is_file():
        raise ConfigError(f"{target}: the controller key map is missing")
    import tomllib

    try:
        document = tomllib.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{target}: cannot be read as TOML ({error})") from None
    unknown_top = sorted(set(document) - {"schema_version", "key"})
    if unknown_top:
        raise ConfigError(f"{target}: top level names unknown key(s): {', '.join(unknown_top)}")
    version = document.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version != KEY_MAP_SCHEMA_VERSION:
        raise ConfigError(
            f"{target}: schema_version must be {KEY_MAP_SCHEMA_VERSION}, found {version!r}"
        )
    raw_keys = document.get("key")
    if not isinstance(raw_keys, list):
        raise ConfigError(f"{target}: [[key]] entries are required")
    allowed = {"env", "toml", "class", "empty", "origin", "sep", "owner", "source", "note"}
    entries: list[KeyEntry] = []
    seen_env: set[str] = set()
    seen_toml: set[str] = set()
    for position, raw in enumerate(raw_keys, 1):
        if not isinstance(raw, dict):
            raise ConfigError(f"{target}: [[key]] entry {position} must be a table")
        unknown = sorted(set(raw) - allowed)
        if unknown:
            raise ConfigError(
                f"{target}: [[key]] entry {position} names unknown key(s): {', '.join(unknown)}"
            )
        env = raw.get("env")
        klass = raw.get("class")
        empty = raw.get("empty", EMPTY_INHERIT)
        origin = raw.get("origin", "shipped")
        if not isinstance(env, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", env):
            raise ConfigError(f"{target}: [[key]] entry {position} has an invalid env name {env!r}")
        if not isinstance(klass, str) or klass not in (CLASS_SETTING, CLASS_DERIVATION, CLASS_EXTERNAL):
            raise ConfigError(f"{target}: key {env} has unknown class {klass!r}")
        if empty not in (EMPTY_INHERIT, EMPTY_CLEAR):
            raise ConfigError(f"{target}: key {env} has unknown empty rule {empty!r}")
        if origin not in ("shipped", "documented"):
            raise ConfigError(f"{target}: key {env} has unknown origin {origin!r}")
        toml_key = raw.get("toml")
        if toml_key is not None:
            if not isinstance(toml_key, str) or toml_key not in flatten_schema():
                raise ConfigError(
                    f"{target}: key {env} names toml key {toml_key!r}, which is not in the schema"
                )
            # Open-map leaves are not addressable by one static env key.
            _spec = flatten_schema()[toml_key]
            if isinstance(_spec, tuple) and _spec and _spec[0] == "open":
                raise ConfigError(
                    f"{target}: key {env} names open-map key {toml_key!r}, which no env key binds"
                )
            if toml_key in seen_toml:
                raise ConfigError(f"{target}: toml key {toml_key} is bound by two env keys")
            seen_toml.add(toml_key)
        elif klass == CLASS_SETTING:
            raise ConfigError(f"{target}: setting key {env} must name its toml key")
        if env in seen_env:
            raise ConfigError(f"{target}: env key {env} is listed twice")
        seen_env.add(env)
        entries.append(
            KeyEntry(
                env=env,
                toml=toml_key,
                klass=klass,
                empty=empty,
                origin=origin,
                sep=raw.get("sep"),
                owner=raw.get("owner"),
                source=raw.get("source"),
                note=raw.get("note"),
            )
        )
    return KeyMap(path=target, entries=tuple(entries))


# --- layers, defaults, env parsing ---------------------------------------------------------


@dataclass(frozen=True)
class LayerInfo:
    layer: str
    name: str
    present: bool
    note: str | None = None


def controller_host_source(
    env: Mapping[str, str] | None = None,
    base: Path | None = None,
    *,
    live: Path | None = None,
    explicit: str | Path | None = None,
    warn=None,
) -> ag_config.Source:
    """Resolve `controller.toml` through agctl's ONE resolver, without the legacy layer.

    Precedence: explicit (`AGCTL_CONTROLLER_TOML`) > `~/.config/agctl/controller.toml` >
    the shipped `controller.defaults.toml`. The legacy `$CONTROLLER_HOME/controller.toml`
    location is deliberately NOT a controller layer: there is ONE host override.
    """

    environment = os.environ if env is None else env
    root = Path.cwd() if base is None else base
    chosen = explicit if explicit is not None else (environment.get(CONTROLLER_EXPLICIT_VAR) or None)
    live_dir = ag_config.live_config_dir(environment, root) if live is None else Path(live)
    return ag_config.resolve(
        CONTROLLER_NAME,
        env=environment,
        base=root,
        live=live_dir,
        explicit=chosen,
        option=CONTROLLER_EXPLICIT_VAR,
        required=True,
        allow_legacy=False,
        warn=warn,
    )


def _read_toml(path: Path) -> dict[str, Any]:
    import tomllib

    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path}: cannot be read as TOML ({error})") from None


def _merge_into(
    merged: dict[str, Any],
    overlay: dict[str, Any],
    layer: str,
    source: str,
    origin: dict[str, tuple[str, str]],
) -> None:
    for key, value in overlay.items():
        merged[key] = value
        origin[key] = (layer, source)


def _parse_env_value(entry: KeyEntry, raw: str, key: str) -> Any:
    kind, values = _leaf_spec(key)
    if kind in (INT, INT0):
        # Canonical decimal only: no sign, whitespace or leading zeros. Shell guards in the
        # launchers match `^[12345678]$` (gate-run.sh CONTROLLER_GATE_SLOTS), and accepting
        # `08` as 8 here would silently widen a value the legacy loader refused.
        if not re.fullmatch(r"0|[1-9][0-9]*", raw):
            raise ConfigError(f"environment {entry.env}: {key} must be an integer, found {raw!r}")
        return int(raw)
    if kind == BOOL:
        lowered = raw.strip().lower()
        if lowered in ("1", "on", "true", "yes"):
            return True
        if lowered in ("0", "off", "false", "no"):
            return False
        raise ConfigError(
            f"environment {entry.env}: {key} must be on/1/true/yes or off/0/false/no, found {raw!r}"
        )
    if kind in (LIST, ARGV):
        if entry.sep == "newline":
            return [item for item in raw.split("\n") if item.strip()]
        return [item for item in raw.split() if item]
    if kind in (STR, TEXT, ROUTE):
        return raw
    if kind == "enum":
        if raw not in values:
            raise ConfigError(
                f"environment {entry.env}: {key} must be one of {', '.join(values)}, found {raw!r}"
            )
        return raw
    raise ConfigError(f"{entry.env}: {key} has an unknown kind")  # pragma: no cover


def _cleared_value(kind: str) -> Any:
    if kind in (LIST, ARGV):
        return []
    return ""


@dataclass(frozen=True)
class Field:
    key: str
    kind: str
    value: Any
    present: bool
    layer: str
    source: str
    env: str | None
    empty_rule: str | None
    cleared: bool
    controlling_derivation: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "kind": self.kind,
            "value": self.value,
            "present": self.present,
            "layer": self.layer,
            "source": self.source,
            "env": self.env,
            "empty_rule": self.empty_rule,
            "cleared": self.cleared,
            "controlling_derivation": self.controlling_derivation,
        }


@dataclass(frozen=True)
class Snapshot:
    schema_version: int
    fields: tuple[Field, ...]
    derivations: tuple[tuple[str, str, str, str], ...]
    layers: tuple[LayerInfo, ...]
    key_map_path: Path
    host_source: ag_config.Source
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def field(self, key: str) -> Field:
        for item in self.fields:
            if item.key == key:
                return item
        raise KeyError(key)

    def value(self, key: str) -> Any:
        return self.field(key).value

    def by_env(self, env_name: str) -> Field | None:
        for item in self.fields:
            if item.env == env_name:
                return item
        return None


def snapshot(
    *,
    env: Mapping[str, str] | None = None,
    base: Path | None = None,
    live: Path | None = None,
    explicit: str | Path | None = None,
    cli: Mapping[str, str] | None = None,
    defaults_path: Path | None = None,
    host_path: Path | None = None,
    key_map: KeyMap | None = None,
    warn=None,
) -> Snapshot:
    """Overlay wheel defaults, host `controller.toml`, caller env and CLI overrides."""

    environment = os.environ if env is None else env
    root = Path.cwd() if base is None else base
    km = load_key_map() if key_map is None else key_map
    warnings: list[str] = []
    emit = warnings.append if warn is None else warn

    wheel_path = ag_config.PACKAGE_DIR / DEFAULTS_NAME if defaults_path is None else Path(defaults_path)
    if not wheel_path.is_file():
        raise ConfigError(f"{wheel_path}: the shipped controller defaults are missing")
    wheel_doc = _read_toml(wheel_path)
    wheel_leaves = validate_document(wheel_doc, wheel_path, complete=True)

    if host_path is not None:
        host_source = ag_config.Source(Path(host_path), ag_config.LAYER_CONFIG)
    else:
        host_source = controller_host_source(environment, root, live=live, explicit=explicit, warn=emit)
    host_present = host_source.layer != ag_config.LAYER_NONE and host_source.path.is_file()
    host_leaves: dict[str, Any] = {}
    if host_source.path != wheel_path and host_source.path.is_file():
        host_leaves = validate_document(_read_toml(host_source.path), host_source.path, complete=False)
    elif host_source.layer == ag_config.LAYER_EXPLICIT and not host_source.path.is_file():
        raise ConfigError(f"{CONTROLLER_EXPLICIT_VAR}={host_source.path}: file does not exist")
    elif host_present and host_source.path == wheel_path:
        host_present = False
    host_layer_name = (
        ag_config.LAYER_CONFIG if host_source.layer == ag_config.LAYER_CONFIG else "explicit"
    )

    merged: dict[str, Any] = {}
    origin: dict[str, tuple[str, str]] = {}
    _merge_into(merged, wheel_leaves, LAYER_WHEEL, str(wheel_path), origin)
    if host_leaves:
        _merge_into(merged, host_leaves, LAYER_HOST, str(host_source.path), origin)

    # Caller environment: only a key with an env binding is read; an empty caller value
    # either INHERITS (the configured value stands) or CLEARS, per the key map.
    env_layer_source = "environment"
    for toml_key, entry in km.env_bindings().items():
        variable = entry.env
        if variable not in environment:
            continue
        raw = environment[variable]
        if raw == "":
            if entry.empty != EMPTY_CLEAR:
                continue
            kind, _values = _leaf_spec(toml_key)
            merged[toml_key] = _cleared_value(kind)
            origin[toml_key] = (LAYER_ENV, variable)
            continue
        merged[toml_key] = _parse_env_value(entry, raw, toml_key)
        origin[toml_key] = (LAYER_ENV, variable)

    for toml_key, raw in (cli or {}).items():
        flat = flatten_schema()
        if toml_key not in flat or (isinstance(flat[toml_key], tuple) and flat[toml_key] and flat[toml_key][0] == "open"):
            raise ConfigError(f"CLI override {toml_key!r} is not a schema key")
        entry = km.by_toml(toml_key)
        if entry is None:
            raise ConfigError(f"CLI override {toml_key!r} has no env binding")
        kind, values = _leaf_spec(toml_key)
        if raw == "" and entry.empty == EMPTY_CLEAR:
            merged[toml_key] = _cleared_value(kind)
            origin[toml_key] = (LAYER_CLI, "cli")
            continue
        if isinstance(raw, str):
            merged[toml_key] = _parse_env_value(entry, raw, toml_key)
        else:
            merged[toml_key] = _check_leaf(kind, values, raw, Path("cli"), toml_key)
        origin[toml_key] = (LAYER_CLI, "cli")

    fields: list[Field] = []
    for dotted, spec in flatten_schema().items():
        if isinstance(spec, tuple) and spec and spec[0] == "open":
            continue  # open maps are emitted as their own leaves below
        kind, _host_fact, _values = _leaf_kind(spec)
        entry = km.by_toml(dotted)
        if dotted in merged:
            layer, source = origin[dotted]
            value = merged[dotted]
            cleared = entry is not None and entry.empty == EMPTY_CLEAR and value in ("", [])
            fields.append(
                Field(
                    key=dotted,
                    kind=kind,
                    value=value,
                    present=True,
                    layer=layer,
                    source=source,
                    env=entry.env if entry is not None else None,
                    empty_rule=entry.empty if entry is not None else None,
                    cleared=cleared,
                    controlling_derivation=None,
                )
            )
        else:
            derivation = (
                "host policy (lib.sh controller_gate_slots_default() = 2 when unset)"
                if dotted == "gate.slots"
                else "host policy (required; no shipped value)"
            )
            fields.append(
                Field(
                    key=dotted,
                    kind=kind,
                    value=None,
                    present=False,
                    layer=LAYER_MISSING,
                    source="",
                    env=entry.env if entry is not None else None,
                    empty_rule=entry.empty if entry is not None else None,
                    cleared=False,
                    controlling_derivation=derivation,
                )
            )
    # Open-map leaves (keepalive observations): one Field per leaf.
    open_spec = flatten_schema()["context.keepalive.observed"]
    entry_spec = open_spec[1]
    open_prefix = "context.keepalive.observed."
    open_values = {
        key: value
        for key, value in merged.items()
        if key.startswith(open_prefix) and key.rsplit(".", 1)[1] in entry_spec
    }
    for dotted, value in open_values.items():
        leaf_name = dotted.rsplit(".", 1)[1]
        kind, _host, _values = _leaf_kind(entry_spec[leaf_name])
        layer, source = origin[dotted]
        fields.append(
            Field(
                key=dotted,
                kind=kind,
                value=value,
                present=True,
                layer=layer,
                source=source,
                env=None,
                empty_rule=None,
                cleared=False,
                controlling_derivation=None,
            )
        )

    layers = (
        LayerInfo(LAYER_WHEEL, str(wheel_path), True, "shipped default (replaced on every release)"),
        LayerInfo(
            LAYER_HOST,
            str(host_source.path),
            bool(host_leaves),
            "explicit AGCTL_CONTROLLER_TOML"
            if host_source.layer == ag_config.LAYER_EXPLICIT
            else f"{host_layer_name} host override (ONE file; no legacy layer)"
            if host_present
            else "no host override (~/.config/agctl/controller.toml absent)",
        ),
        LayerInfo(LAYER_ENV, env_layer_source, any(f.layer == LAYER_ENV for f in fields), "caller environment"),
        LayerInfo(LAYER_CLI, "cli", any(f.layer == LAYER_CLI for f in fields), "selected CLI overrides"),
    )
    return Snapshot(
        schema_version=SCHEMA_VERSION,
        fields=tuple(fields),
        derivations=DERIVATIONS,
        layers=layers,
        key_map_path=km.path,
        host_source=host_source,
        warnings=tuple(warnings),
    )


def check_route_references(snap: Snapshot, routes: Mapping[str, Any]) -> None:
    """A route-typed choice must name a declared route; a missing one is a refusal."""

    for item in snap.fields:
        if item.kind != ROUTE or item.value in (None, ""):
            continue
        if item.value not in routes:
            raise ConfigError(
                f"{item.key}: names route {item.value!r} (from {item.source}), which the route "
                f"registry does not declare; declared routes: {', '.join(sorted(routes)) or '(none)'}"
            )


# --- typed projections ----------------------------------------------------------------------


def null_projection(snap: Snapshot, key_map: KeyMap | None = None) -> bytes:
    """NUL-delimited `ENV=value` scalar records for temporary Bash consumers.

    Only setting fields bound to an env key are emitted. Lists use the key map's separator
    (`newline` for argv, `space` for path/command lists). A cleared field is emitted EMPTY
    so a consumer can refuse it instead of reading an inherited value. The record carries
    no secret key by schema; any NUL in a value was refused at validation.
    """

    km = load_key_map() if key_map is None else key_map
    chunks: list[bytes] = []
    for item in snap.fields:
        if item.env is None:
            continue
        entry = km.by_env(item.env)
        if entry is None or entry.klass != CLASS_SETTING or entry.toml != item.key:
            continue
        value = item.value
        if value is None:
            continue
        if isinstance(value, list):
            separator = "\n" if entry.sep == "newline" else " "
            rendered = separator.join(str(part) for part in value)
        elif isinstance(value, bool):
            rendered = "1" if value else "0"
        else:
            rendered = str(value)
        chunks.append(f"{item.env}={rendered}".encode("utf-8") + b"\x00")
    return b"".join(chunks)


def json_projection(snap: Snapshot) -> dict[str, Any]:
    """Schema-versioned JSON snapshot for Node consumers (`agctl-controller-config/1`)."""

    return {
        "schema": JSON_PROJECTION_SCHEMA,
        "schema_version": snap.schema_version,
        "source": {
            "host": {"path": str(snap.host_source.path), "layer": snap.host_source.layer},
            "wheel": str(ag_config.PACKAGE_DIR / DEFAULTS_NAME),
        },
        "layers": [
            {"layer": item.layer, "name": item.name, "present": item.present, "note": item.note}
            for item in snap.layers
        ],
        "fields": {item.key: item.as_dict() for item in snap.fields},
        "derivations": [
            {"key": key, "env": env, "owner": owner, "meaning": meaning}
            for key, env, owner, meaning in snap.derivations
        ],
    }


# --- legacy host-file import preview (read-only, never evaluates shell text) -------------


@dataclass(frozen=True)
class LegacyRecord:
    line: int
    env: str | None
    raw: str
    value: str | None
    klass: str
    toml_key: str | None
    needs_human: bool
    reason: str | None
    secret: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "env": self.env,
            "class": self.klass,
            "toml_key": self.toml_key,
            "needs_human": self.needs_human,
            "reason": self.reason,
            "secret": self.secret,
            "value": None if self.secret else self.value,
        }


_ASSIGNMENT_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
_ANSI_RE = re.compile(r"^\$'((?:[^'\\]|\\.)*)'$", re.DOTALL)
_SINGLE_RE = re.compile(r"^'([^']*)'$", re.DOTALL)
_DOUBLE_RE = re.compile(r'^"([^"]*)"$', re.DOTALL)
_ANSI_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"', "0": "\x00"}


def _decode_ansi(text: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char != "\\":
            out.append(char)
            index += 1
            continue
        if index + 1 >= len(text):
            raise ValueError("trailing backslash")
        nxt = text[index + 1]
        if nxt not in _ANSI_ESCAPES:
            raise ValueError(f"unsupported ANSI-C escape \\{nxt}")
        out.append(_ANSI_ESCAPES[nxt])
        index += 2
    return "".join(out)


def _expandable(value: str) -> str | None:
    """Why a value needs human resolution, or None when it is a plain literal."""

    if "$(" in value:
        return "command substitution ($(...)) is executable shell; replace with an explicit value"
    if "`" in value:
        return "backtick command substitution is executable shell; replace with an explicit value"
    if "$" in value:
        return "shell variable expansion; replace with the expanded value or a documented derivation"
    return None


def parse_legacy_host_file(text: str, key_map: KeyMap | None = None) -> tuple[list[LegacyRecord], list[LegacyRecord]]:
    """Parse a `.env.controller.local` text WITHOUT evaluating it.

    Returns `(assignments, problems)`: every assignment line as a LegacyRecord (classified
    setting/derivation/external/unknown/secret, a value needing human resolution flagged)
    and every non-assignment, non-comment line as a problem record. Nothing here runs a
    shell: a `$(...)` or a backtick is REFUSED (flagged), never executed.
    """

    km = load_key_map() if key_map is None else key_map
    assignments: list[LegacyRecord] = []
    problems: list[LegacyRecord] = []
    for number, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _ASSIGNMENT_RE.match(line)
        if match is None:
            problems.append(
                LegacyRecord(
                    line=number,
                    env=None,
                    raw=line,
                    value=None,
                    klass=CLASS_UNKNOWN,
                    toml_key=None,
                    needs_human=True,
                    reason="unsupported shell construct: only blank/comment and NAME=value lines are supported",
                    secret=False,
                )
            )
            continue
        env_name, value_text = match.group(1), match.group(2)
        entry = km.by_env(env_name)
        secret = is_secret_name(env_name)
        klass = CLASS_SECRET if secret else (entry.klass if entry is not None else CLASS_UNKNOWN)
        toml_key = entry.toml if entry is not None else None
        value: str | None = value_text
        needs_human = False
        reason: str | None = None
        if _ANSI_RE.match(value_text):
            try:
                value = _decode_ansi(_ANSI_RE.match(value_text).group(1))
            except ValueError as error:
                value, needs_human, reason = None, True, f"ANSI-C quoting not decoded: {error}"
        elif value_text.startswith("$'"):
            value, needs_human, reason = None, True, "only one complete ANSI-C quoted word is supported"
        elif _SINGLE_RE.match(value_text):
            value = _SINGLE_RE.match(value_text).group(1)
        elif _DOUBLE_RE.match(value_text):
            value = _DOUBLE_RE.match(value_text).group(1)
        if not needs_human and value is not None and not _SINGLE_RE.match(value_text):
            why = _expandable(value)
            if why is not None:
                needs_human, reason = True, why
        if not secret and not needs_human and entry is not None and entry.klass == CLASS_DERIVATION:
            needs_human = True
            reason = (
                f"{entry.klass} key: owned by {entry.owner or 'another owner'}; no controller.toml key"
            )
        assignments.append(
            LegacyRecord(
                line=number,
                env=env_name,
                raw=line,
                value=value,
                klass=klass,
                toml_key=toml_key,
                needs_human=needs_human,
                reason=reason,
                secret=secret,
            )
        )
    return assignments, problems


def default_legacy_host_files(
    env: Mapping[str, str] | None = None, base: Path | None = None
) -> list[tuple[str, Path]]:
    """The legacy host files a host may carry, in the shell loader's search order.

    Explicit `CONTROLLER_CONFIG_HOST_FILE` > `$CONTROLLER_HOME/.env.controller.local` >
    `$CONTROLLER_HOME/controller.local.env` > `~/.config/agctl/.env.controller.local`
    (the TOML home's legacy-named shell file). Read-only: nothing is created or moved.
    """

    environment = os.environ if env is None else env
    root = Path.cwd() if base is None else base
    home = (
        Path(environment.get("HOME")).expanduser() if environment.get("HOME") else Path("~").expanduser()
    )
    controller_home = ag_config.expand(
        environment.get(ag_config.HOME_VAR) or "~/controller", root
    )
    explicit = environment.get("CONTROLLER_CONFIG_HOST_FILE")
    if explicit:
        return [("explicit CONTROLLER_CONFIG_HOST_FILE", Path(explicit).expanduser())]
    candidates = [
        ("live-config home shell file", ag_config.live_config_dir(environment, root) / ".env.controller.local"),
        ("controller home", controller_home / ".env.controller.local"),
        ("legacy controller home name", controller_home / "controller.local.env"),
    ]
    _ = home  # HOME is read through live_config_dir and expand; kept for clarity
    return candidates


def import_preview(
    legacy_files: list[tuple[str, Path]] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    base: Path | None = None,
    key_map: KeyMap | None = None,
    shell_keys: list[str] | None = None,
) -> dict[str, Any]:
    """Read-only validation + import preview of the legacy `.env.controller.local` file(s).

    Enumerates every key of the shipped `.env.controller` (from the key map's `shipped`
    entries, checked against the real file by the test suite) and classifies it; reports
    the host file's assignments classified the same way, flagging any value that needs a
    human (executable/unsupported shell expression, an owned derivation, an external
    reference) and redacting credential-shaped values.
    """

    km = load_key_map() if key_map is None else key_map
    files = default_legacy_host_files(env, base) if legacy_files is None else legacy_files
    shipped = [entry for entry in km.entries if entry.origin == "shipped"]
    declared = {entry.env for entry in shipped}
    if shell_keys is not None:
        # When a caller passes the real .env.controller's key list, any key it names which
        # the map does not is an UNKNOWN key (the map is stale) — reported, never ignored.
        missing_from_map = sorted(set(shell_keys) - declared)
    else:
        missing_from_map = []
    counts = {CLASS_SETTING: 0, CLASS_DERIVATION: 0, CLASS_EXTERNAL: 0}
    for entry in shipped:
        counts[entry.klass] = counts.get(entry.klass, 0) + 1
    files_report: list[dict[str, Any]] = []
    for label, path in files:
        exists = path.is_file()
        report: dict[str, Any] = {"label": label, "path": str(path), "exists": exists}
        if exists:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as error:
                report.update(
                    {"readable": False, "error": f"cannot read: {error}", "assignments": [], "problems": []}
                )
                files_report.append(report)
                continue
            assignments, problems = parse_legacy_host_file(text, km)
            report.update(
                {
                    "readable": True,
                    "assignments": [item.as_dict() for item in assignments],
                    "problems": [item.as_dict() for item in problems],
                    "needs_human": [
                        item.env or f"line {item.line}"
                        for item in [*assignments, *problems]
                        if item.needs_human
                    ],
                }
            )
        files_report.append(report)
    return {
        "schema": "agctl-controller-config-import-preview/1",
        "key_map": str(km.path),
        "key_map_schema_version": KEY_MAP_SCHEMA_VERSION,
        "shipped_keys": {
            "total": len(shipped),
            "counts": counts,
            "missing_from_map": missing_from_map,
        },
        "files": files_report,
    }


def render_preview(preview: Mapping[str, Any]) -> str:
    """Human-readable import preview: counts first, then per-file assignments."""

    shipped = preview["shipped_keys"]
    counts = shipped["counts"]
    lines = [
        f"controller config import preview (key map: {preview['key_map']})",
        f"shipped .env.controller keys: {shipped['total']} "
        f"(setting {counts.get(CLASS_SETTING, 0)}, derivation {counts.get(CLASS_DERIVATION, 0)}, "
        f"external {counts.get(CLASS_EXTERNAL, 0)})",
    ]
    if shipped.get("missing_from_map"):
        lines.append(f"WARNING: keys in .env.controller missing from the map: {', '.join(shipped['missing_from_map'])}")
    for report in preview["files"]:
        state = "readable" if report.get("readable") else ("absent" if not report["exists"] else "UNREADABLE")
        lines.append(f"{report['label']}: {report['path']} ({state})")
        if not report["exists"]:
            continue
        if not report.get("readable"):
            lines.append(f"  ERROR: {report.get('error')}")
            continue
        for item in report["assignments"]:
            shown = "<redacted>" if item["secret"] else ("" if item["value"] is None else item["value"])
            target = f" -> {item['toml_key']}" if item["toml_key"] else ""
            flag = f"  NEEDS HUMAN: {item['reason']}" if item["needs_human"] else ""
            lines.append(
                f"  line {item['line']}: {item['env']} [{item['class']}]{target} = {shown}{flag}"
            )
        for item in report["problems"]:
            lines.append(f"  line {item['line']}: PROBLEM [{item['class']}] {item['reason']}")
        if report.get("needs_human"):
            lines.append(f"  needs human resolution: {', '.join(report['needs_human'])}")
    return "\n".join(lines)


def render_snapshot(snap: Snapshot) -> str:
    """Human-readable effective snapshot: one row per key with layer and source."""

    lines = [
        f"controller config (schema {snap.schema_version}; live since 2026-12-29 — the shell launchers read this snapshot through lib.sh; legacy .env.controller.local only through AGCTL_CONTROLLER_CONFIG_LEGACY=1)",
        f"key map: {snap.key_map_path}",
    ]
    for layer in snap.layers:
        lines.append(
            f"layer {layer.layer}: {layer.name} ({'present' if layer.present else 'absent'}; {layer.note})"
        )
    lines.append("effective snapshot:")
    for item in snap.fields:
        if not item.present:
            derivation = item.controlling_derivation or "unset"
            lines.append(f"  {item.key} = <missing> [{item.layer}] ({derivation})")
            continue
        value = item.value
        if isinstance(value, str) and ("\n" in value or len(value) > 120):
            shown = f"{len(value.encode('utf-8'))} bytes (multiline)"
        else:
            shown = repr(value)
        cleared = " CLEARED" if item.cleared else ""
        lines.append(f"  {item.key} = {shown} [{item.layer}] source={item.source}{cleared}")
    lines.append("derivations (not keys of controller.toml):")
    for key, env_name, owner, meaning in snap.derivations:
        lines.append(f"  {key} ({env_name}): owner={owner}; {meaning}")
    return "\n".join(lines)
