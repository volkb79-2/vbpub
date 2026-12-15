"""Where `agctl estate` reads from — resolved once, named per field, never guessed.

Design references: DESIGN section 3 (``CONTROLLER_NAME``, ``$CONTROLLER_HOME``), section 4
(run registry and its one-release legacy window: default ``CONTROLLER_RUNS_DIR``,
``$CONTROLLER_HOME/runs`` and ``~/c5-runs``) and section 4a (peer state dirs).

Rules this module keeps:

* Every path comes from the environment or from ``agctl.toml``; nothing in this package
  hard-codes a checkout, a runs directory or a state directory.
* An UNSET variable resolves to the documented default of section 3/4 — a policy choice that
  is correct in the absence of information. A variable that is SET and names a nonexistent
  directory is not a fallback case: the reader reports that source as missing instead.
* A MALFORMED ``agctl.toml`` refuses (exit 2), naming the file and the key. Ignoring it
  silently would hide a ``legacy_dirs`` set the caller relies on; that is a masked default.
"""

from __future__ import annotations

import math
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

HOME_VAR = "CONTROLLER_HOME"
RUNS_VAR = "CONTROLLER_RUNS_DIR"
REPO_VAR = "CONTROLLER_REPO"
TOML_VAR = "AGCTL_TOML"
# The gate result directory override of `remote-gate.sh:225` (`${CONTROLLER_REMOTE_OUT:-...}`).
REMOTE_OUT_VAR = "CONTROLLER_REMOTE_OUT"
TOML_NAME = "agctl.toml"
REPO_STATE_DIR = ".controller-state"
# The gate lock directory of `remote-gate.sh:184` (`$CONTROLLER_HOME/remote-gate-locks`).
GATE_LOCK_DIR = "remote-gate-locks"
# The gate results directory of `remote-gate.sh:225`.
GATE_OUT_DIR = "remote-gates"
# The legacy flat-file runs directories of DESIGN section 4, read-only inputs for the
# one-release window. The registry of slice 2 writes only under its own runs dir.
LEGACY_RUNS_DIRS = ("c5-runs",)
# The post-migration peer state home of DESIGN section 3 (`~/controller-state/<name>/`).
PEERS_DIRNAME = "controller-state"

CONTEXT_DEFAULTS = {
    "min_growth_samples": 5,
    "recent_requests": 30,
    "min_reset_samples": 3,
}
CONTEXT_KEYS = frozenset(CONTEXT_DEFAULTS)
ROLE_PROFILE_KEYS = frozenset(
    {
        "id",
        "role",
        "model",
        "effort",
        "context_window",
        "output_reserve",
        "fresh",
        "cache_read",
        "output",
        "cache_write",
        "write_fraction",
        "history_miss_fraction",
        "compact_hint_percent",
    }
)
# compact_hint_percent is optional: a profile that declares no hint is legal, and
# `agctl context hint` then REFUSES rather than inventing a percentage.
ROLE_PROFILE_REQUIRED = ROLE_PROFILE_KEYS - {"cache_write", "write_fraction", "compact_hint_percent"}


class ConfigError(Exception):
    """A configuration file or value that cannot be read as declared (usage, exit 2).

    It carries `exit_code = 2` explicitly: cli-extended reads `getattr(exc, "exit_code", 1)`, so
    without this the documented exit code (README "exit 2", DESIGN section 4) would silently be
    1, and a script testing for a configuration refusal would see a runtime failure instead.
    """

    exit_code = 2


@dataclass(frozen=True)
class ContextSettings:
    """Algorithm sample sizes; these are not context-window or yield thresholds."""

    min_growth_samples: int = CONTEXT_DEFAULTS["min_growth_samples"]
    recent_requests: int = CONTEXT_DEFAULTS["recent_requests"]
    min_reset_samples: int = CONTEXT_DEFAULTS["min_reset_samples"]

    def as_dict(self) -> dict[str, int]:
        return {
            "min_growth_samples": self.min_growth_samples,
            "recent_requests": self.recent_requests,
            "min_reset_samples": self.min_reset_samples,
        }


@dataclass(frozen=True)
class RoleProfile:
    """Explicit pricing and headroom facts for one role/model/effort tuple."""

    id: str
    role: str
    model: str
    effort: str
    context_window: int
    output_reserve: int
    fresh: float
    cache_read: float
    output: float
    history_miss_fraction: float
    cache_write: float | None = None
    write_fraction: float = 0.0
    compact_hint_percent: int | None = None

    def advice_values(self) -> dict[str, object]:
        """Return a new mapping suitable for the live advice configuration."""

        pricing: dict[str, float | None] = {
            "fresh": self.fresh,
            "cache_read": self.cache_read,
            "output": self.output,
        }
        if self.cache_write is not None:
            pricing["cache_write"] = self.cache_write
            pricing["write_fraction"] = self.write_fraction
        elif self.write_fraction:
            pricing["write_fraction"] = self.write_fraction
        return {
            "pricing": pricing,
            "context_window": self.context_window,
            "output_reserve": self.output_reserve,
            "history_miss_fraction": self.history_miss_fraction,
        }


@dataclass(frozen=True)
class Config:
    """The resolved read inputs, each one attributable."""

    home: Path
    runs_dirs: tuple[Path, ...]
    state_dirs: tuple[Path, ...]
    repo_state_dir: Path | None
    peers_dir: Path
    gate_lock_dir: Path
    remote_gate_out: Path
    toml_path: Path
    toml_state: str  # "absent" | "loaded"
    toml_legacy_dirs: tuple[Path, ...]
    # The repository the caller DECLARED (`CONTROLLER_REPO`), or None. The git reader takes this
    # first and the caller's cwd second, never the controller home: a home that happens to be a
    # checkout would otherwise silently describe a different repository than the one the peer
    # paths come from.
    repo: str | None = None
    context: ContextSettings = field(default_factory=ContextSettings)
    role_profiles: tuple[RoleProfile, ...] = ()
    # The AGC-12 selection policies, validated at load ([[selection]] in agctl.toml). Typed
    # loosely here and narrowed by `selection.build_policy`, because importing `selection`
    # at module scope would close a cycle through this module's own `ConfigError`.
    selection: tuple[object, ...] = ()


def expand(value: str, base: Path) -> Path:
    """``~`` expands; a relative value resolves against ``base`` (lib.sh's own rule)."""

    text = value.strip()
    if not text:
        raise ConfigError("a path value names no directory (empty string)")
    path = Path(text).expanduser()
    resolved = path if path.is_absolute() else base / path
    # A `..` in a path is resolved here, once, so every consumer compares the same spelling
    # (`a/../b` and `b` must not look like two directories in `runs_dirs` or in a report).
    return Path(os.path.normpath(resolved))


def _dedupe(paths: list[Path]) -> tuple[Path, ...]:
    seen: dict[str, None] = {}
    for path in paths:
        seen.setdefault(str(path), None)
    return tuple(Path(text) for text in seen)


def _positive_integer(value: object, path: Path, label: str, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"{path}: {label}.{key} must be a positive integer")
    return value


def _number(value: object, path: Path, label: str, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ConfigError(f"{path}: {label}.{key} must be a finite non-negative number")
    return float(value)


def _fraction(value: object, path: Path, label: str, key: str) -> float:
    number = _number(value, path, label, key)
    if number > 1:
        raise ConfigError(f"{path}: {label}.{key} must be between 0 and 1")
    return number


def _text(value: object, path: Path, label: str, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path}: {label}.{key} must be a non-empty string")
    return value


def _context_settings(raw: object, path: Path) -> ContextSettings:
    label = "[context]"
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: {label} must be a table")
    unknown = sorted(set(raw) - CONTEXT_KEYS)
    if unknown:
        raise ConfigError(f"{path}: {label} has unknown key(s): {', '.join(unknown)}")
    values = dict(CONTEXT_DEFAULTS)
    for key, value in raw.items():
        values[key] = _positive_integer(value, path, label, key)
    return ContextSettings(**values)


def _role_profile(raw: object, position: int, path: Path) -> RoleProfile:
    label = f"[[role_profile]] entry {position}"
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: {label} must be a table")
    unknown = sorted(set(raw) - ROLE_PROFILE_KEYS)
    if unknown:
        raise ConfigError(f"{path}: {label} has unknown key(s): {', '.join(unknown)}")
    for key in sorted(ROLE_PROFILE_REQUIRED - set(raw)):
        raise ConfigError(f"{path}: {label} is missing required key {key!r}")

    profile_id = _text(raw["id"], path, label, "id")
    role = _text(raw["role"], path, label, "role")
    model = _text(raw["model"], path, label, "model")
    effort = _text(raw["effort"], path, label, "effort")
    from .capability import check_effort

    try:
        check_effort(effort)
    except ConfigError as error:
        raise ConfigError(f"{path}: {label}.effort: {error}") from None

    context_window = _positive_integer(raw["context_window"], path, label, "context_window")
    output_reserve = _positive_integer(raw["output_reserve"], path, label, "output_reserve")
    if output_reserve >= context_window:
        raise ConfigError(f"{path}: {label}.output_reserve must be less than context_window")
    fresh = _number(raw["fresh"], path, label, "fresh")
    cache_read = _number(raw["cache_read"], path, label, "cache_read")
    output = _number(raw["output"], path, label, "output")
    history_miss_fraction = _fraction(raw["history_miss_fraction"], path, label, "history_miss_fraction")
    cache_write = None
    if "cache_write" in raw:
        cache_write = _number(raw["cache_write"], path, label, "cache_write")
        if "write_fraction" not in raw:
            raise ConfigError(f"{path}: {label}.write_fraction is required when cache_write is set")
    write_fraction = 0.0
    if "write_fraction" in raw:
        write_fraction = _fraction(raw["write_fraction"], path, label, "write_fraction")
        if write_fraction > 0 and cache_write is None:
            raise ConfigError(f"{path}: {label}.write_fraction requires cache_write")

    hint = None
    if "compact_hint_percent" in raw:
        hint = _positive_integer(raw["compact_hint_percent"], path, label, "compact_hint_percent")
        if hint > 100:
            raise ConfigError(f"{path}: {label}.compact_hint_percent must be at most 100")
        hint_tokens = round(context_window * hint / 100)
        if hint_tokens > context_window - output_reserve:
            raise ConfigError(
                f"{path}: {label}.compact_hint_percent would put the hint at {hint_tokens} tokens, "
                f"above the usable window {context_window - output_reserve}"
            )

    return RoleProfile(
        id=profile_id,
        role=role,
        model=model,
        effort=effort,
        context_window=context_window,
        output_reserve=output_reserve,
        fresh=fresh,
        cache_read=cache_read,
        output=output,
        history_miss_fraction=history_miss_fraction,
        cache_write=cache_write,
        write_fraction=write_fraction,
        compact_hint_percent=hint,
    )


def _selection_table(raw: object, position: int, path: Path) -> object:
    """One `[[selection]]` table: validated HERE, through `selection.build_policy`.

    The policy is validated at load rather than at use, so a malformed floor refuses every
    verb that reads this file instead of one that happens to select. Imported lazily: the
    cycle is config → selection → config (for `ConfigError`), and a lazy import is the
    smallest break in it.
    """

    from .selection import build_policy

    if not isinstance(raw, dict):
        raise ConfigError(
            f"{path}: [[selection]] entry {position} must be a table, found "
            f"{type(raw).__name__}"
        )
    return build_policy(raw, path=path)


def _read_toml(
    path: Path,
) -> tuple[tuple[Path, ...], ContextSettings, tuple[RoleProfile, ...], tuple[object, ...]]:
    """Read strict runs, context, role-profile and selection settings from one ``agctl.toml``."""

    if not path.is_file():
        return (), ContextSettings(), (), ()
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path}: cannot be read as TOML ({error})") from None
    unknown_top = sorted(set(document) - {"runs", "context", "role_profile", "selection"})
    if unknown_top:
        raise ConfigError(f"{path}: top level names unknown key(s): {', '.join(unknown_top)}")

    runs = document.get("runs")
    if runs is None:
        legacy = ()
    else:
        if not isinstance(runs, dict):
            raise ConfigError(f"{path}: [runs] must be a table")
        unknown = sorted(set(runs) - {"legacy_dirs"})
        if unknown:
            raise ConfigError(f"{path}: [runs] names unknown key(s): {', '.join(unknown)}")
        declared = runs.get("legacy_dirs", ())
        if not isinstance(declared, list) or not all(isinstance(item, str) for item in declared):
            raise ConfigError(f"{path}: [runs].legacy_dirs must be a list of path strings")
        legacy = tuple(expand(item, path.parent) for item in declared)

    context = (
        _context_settings(document["context"], path)
        if "context" in document
        else ContextSettings()
    )
    profiles_raw = document.get("role_profile", [])
    if not isinstance(profiles_raw, list):
        raise ConfigError(f"{path}: [[role_profile]] must be an array of tables")
    profiles = tuple(_role_profile(item, index, path) for index, item in enumerate(profiles_raw, 1))
    profile_ids = [profile.id for profile in profiles]
    if len(profile_ids) != len(set(profile_ids)):
        duplicate = next(profile_id for profile_id in profile_ids if profile_ids.count(profile_id) > 1)
        raise ConfigError(f"{path}: [[role_profile]].id duplicates profile id {duplicate!r}")

    selection_raw = document.get("selection", [])
    if not isinstance(selection_raw, list):
        raise ConfigError(f"{path}: [[selection]] must be an array of tables")
    selections = tuple(_selection_table(item, index, path) for index, item in enumerate(selection_raw, 1))
    # Two policies for one role: `select()` would have to guess which the controller meant.
    roles = [getattr(policy, "role") for policy in selections]
    if len(roles) != len(set(roles)):
        duplicate_role = next(role for role in roles if roles.count(role) > 1)
        raise ConfigError(f"{path}: [[selection]].role duplicates the policy role {duplicate_role!r}")
    return legacy, context, profiles, selections


def load(env: Mapping[str, str] | None = None, *, cwd: Path | None = None) -> Config:
    """Resolve the read inputs from ``env`` (default ``os.environ``) and the caller's cwd."""

    environment = os.environ if env is None else env
    base = Path.cwd() if cwd is None else Path(cwd)

    home = expand(environment.get(HOME_VAR) or "~/controller", base)

    runs: list[Path] = []
    configured = environment.get(RUNS_VAR)
    if configured:
        runs.append(expand(configured, base))
    runs.append(home / "runs")
    runs.extend(Path("~").expanduser() / name for name in LEGACY_RUNS_DIRS)

    toml_path = home / TOML_NAME
    explicit = environment.get(TOML_VAR)
    if explicit:
        toml_path = expand(explicit, base)
        if not toml_path.is_file():
            # The caller named a file that has no other source: absence is a configuration
            # error, never silently "no settings".
            raise ConfigError(f"{TOML_VAR}={explicit}: file does not exist")
    legacy, context, profiles, selections = _read_toml(toml_path)
    toml_state = "loaded" if toml_path.is_file() else "absent"

    repo_state: Path | None = None
    repo = environment.get(REPO_VAR) or None
    if repo:
        repo_state = expand(repo, base) / REPO_STATE_DIR
    peers = home.parent / PEERS_DIRNAME
    configured_out = environment.get(REMOTE_OUT_VAR)
    remote_gate_out = expand(configured_out, base) if configured_out else home / GATE_OUT_DIR

    return Config(
        home=home,
        runs_dirs=_dedupe([*runs, *legacy]),
        state_dirs=_dedupe([path for path in (repo_state, peers) if path is not None]),
        repo_state_dir=repo_state,
        peers_dir=peers,
        gate_lock_dir=home / GATE_LOCK_DIR,
        remote_gate_out=remote_gate_out,
        toml_path=toml_path,
        toml_state=toml_state,
        toml_legacy_dirs=legacy,
        repo=repo,
        context=context,
        role_profiles=profiles,
        selection=selections,
    )
