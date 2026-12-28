"""Where `agctl estate` reads from — resolved once, named per field, never guessed.

Design references: DESIGN section 3 (``CONTROLLER_NAME``, ``$CONTROLLER_HOME``), section 4
(run registry and its one-release legacy window: default ``CONTROLLER_RUNS_DIR``,
``$CONTROLLER_HOME/runs`` and ``~/c5-runs``) and section 4a (peer state dirs).

Rules this module keeps:

* Every path comes from the environment or from ``agctl.toml``; nothing in this package
  hard-codes a checkout, a runs directory or a state directory.
* **ONE resolver, one precedence, for every named file.** `resolve()` is the single place a
  live file is chosen from; no reader joins a path of its own. A value in `~/.config/agctl/`
  can therefore never be silently ignored while `$CONTROLLER_HOME/` quietly decides.
* An UNSET variable resolves to the documented default of section 3/4 — a policy choice that
  is correct in the absence of information. A variable that is SET and names a nonexistent
  directory is not a fallback case: the reader reports that source as missing instead.
* A MALFORMED ``agctl.toml`` refuses (exit 2), naming the file and the key. Ignoring it
  silently would hide a ``legacy_dirs`` set the caller relies on; that is a masked default.
"""

from __future__ import annotations

import math
import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

HOME_VAR = "CONTROLLER_HOME"
# The operator's LIVE-CONFIG home (the operator's decision of 2026-12-16): every named file is
# looked up here FIRST, so a value placed in it is never silently ignored.
XDG_CONFIG_VAR = "XDG_CONFIG_HOME"
USER_HOME_VAR = "HOME"
CONFIG_DIR_NAME = "agctl"
# A shipped default states its role in its NAME: `*.defaults.toml`, never `*.sample` —
# "sample" reads as "copy this", while these files ARE the defaults the wheel carries.
DEFAULTS_SUFFIX = ".defaults.toml"
# The package directory carrying the shipped defaults. A module constant so a witness can point
# it at a directory holding none (the "nothing resolves" arm must stay reachable).
PACKAGE_DIR = Path(__file__).resolve().parent

# The layers a named file may resolve from. `explicit` is the caller's own value; `config` is
# `~/.config/agctl/`; `legacy` is `$CONTROLLER_HOME/`; `default` is the shipped file; `none`
# means no layer holds it (the caller decides whether that is an absence or a refusal).
LAYER_EXPLICIT = "explicit"
LAYER_CONFIG = "config"
LAYER_LEGACY = "legacy"
LAYER_DEFAULT = "default"
LAYER_NONE = "none"
RUNS_VAR = "CONTROLLER_RUNS_DIR"
REPO_VAR = "CONTROLLER_REPO"
TOML_VAR = "AGCTL_TOML"
# The gate result directory override of `remote-gate.sh:225` (`${CONTROLLER_REMOTE_OUT:-...}`).
REMOTE_OUT_VAR = "CONTROLLER_REMOTE_OUT"
TOML_NAME = "agctl.toml"
SELECTION_NAME = "selection.toml"
SELECTION_SCHEMA_VERSION = 1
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
# The per-MODEL price table (DEC-016): `models.toml`, resolved through the one resolver like
# the registries, plus optional inline `[model."<id>"]` / `[provider."<p>".model."<id>"]`
# tables in `agctl.toml` that override it. Rates are USD per million tokens; `factor`
# (default 1.0) multiplies ALL rates.
MODELS_NAME = "models.toml"
MODELS_SCHEMA_VERSION = 1
MODEL_TABLE = "model"
PROVIDER_TABLE = "provider"
MODEL_PRICE_KEYS = frozenset({"input", "output", "cache_read", "cache_write", "write_fraction", "factor"})
MODEL_PRICE_REQUIRED = frozenset({"input", "output", "cache_read"})
# The price keys a `[[role_profile]]` could repeat from the model table. A profile that
# declares any of them for a model that IS in the table refuses: one price for one model has
# ONE home (DECISION-2026-12-PRODUCT-SHAPE §4b). `fresh` maps to the table's `input`.
PROFILE_PRICE_KEYS = frozenset({"fresh", "cache_read", "output", "cache_write", "write_fraction"})
ROLE_PROFILE_KEYS = frozenset(
    {
        "id",
        "role",
        "model",
        "provider",
        "effort",
        "context_window",
        "output_reserve",
        "history_miss_fraction",
        "compact_hint_percent",
    }
) | PROFILE_PRICE_KEYS
# compact_hint_percent and provider are optional: a profile that declares no hint is legal,
# and `agctl context hint` then REFUSES rather than inventing a percentage.
# Prices are NOT required on the profile: they resolve from the model table, and an
# explicit price is accepted only for a model the table does not declare.
ROLE_PROFILE_REQUIRED = ROLE_PROFILE_KEYS - {
    "provider",
    "compact_hint_percent",
    *PROFILE_PRICE_KEYS,
}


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
class ModelPrice:
    """One model's base prices (USD per million tokens) and a cost `factor`.

    `input` is the table's spelling of `Pricing.fresh`. `factor` multiplies ALL rates
    (DEC-016: eco is billed at 0.27x); `effective()` returns the dict `Pricing` consumes,
    WITHOUT a `factor` key (Pricing is strict).
    """

    input: float
    output: float
    cache_read: float
    cache_write: float | None = None
    write_fraction: float | None = None
    factor: float = 1.0

    def effective(self) -> dict[str, float | None]:
        """The three (or five) rates with `factor` applied, in the `Pricing` dict shape."""

        def scaled(value: float | None) -> float | None:
            return None if value is None else value * self.factor

        pricing: dict[str, float | None] = {
            "fresh": self.input * self.factor,
            "cache_read": self.cache_read * self.factor,
            "output": self.output * self.factor,
        }
        if self.cache_write is not None:
            pricing["cache_write"] = scaled(self.cache_write)
            pricing["write_fraction"] = self.write_fraction
        elif self.write_fraction:
            pricing["write_fraction"] = self.write_fraction
        return pricing


@dataclass(frozen=True)
class ModelTable:
    """The loaded model price table: model defaults + per-provider overrides.

    Built from `models.toml` (layered through `resolve`) and then layered with any inline
    `[model."<id>"]` / `[provider."<p>".model."<id>"]` tables in `agctl.toml`.
    """

    source: Path
    models: Mapping[str, ModelPrice] = field(default_factory=dict)
    providers: Mapping[str, Mapping[str, ModelPrice]] = field(default_factory=dict)
    layer: str = LAYER_NONE

    def resolve(self, model: str, provider: str | None = None) -> ModelPrice | None:
        """The price for `model`, preferring a per-provider override when `provider` is named.

        Returns None for an unknown model with no override: the caller decides whether that
        is a refusal (a `[[role_profile]]` without explicit prices) or absent.
        """

        override = self.providers.get(provider or "", {}).get(model) if provider else None
        if override is not None:
            return override
        return self.models.get(model)


@dataclass(frozen=True)
class RoleProfile:
    """Headroom and identity facts for one role/model/effort tuple; price resolves from the table."""

    id: str
    role: str
    model: str
    effort: str
    context_window: int
    output_reserve: int
    history_miss_fraction: float
    price: ModelPrice
    provider: str | None = None
    compact_hint_percent: int | None = None

    def advice_values(self) -> dict[str, object]:
        """Return a new mapping suitable for the live advice configuration.

        The `pricing` dict is the EFFECTIVE (factor-applied) pricing in the shape
        `Pricing(**pricing)` accepts; `factor` is deliberately not a key here because
        `Pricing` is strict and rejects unknown fields.
        """

        return {
            "pricing": self.price.effective(),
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
    # The resolved model price table (DEC-016) when any role profile or inline `[model]`
    # table needed it; None when no pricing was read at all.
    model_prices: ModelTable | None = None
    # The AGC-12 selection policies, validated at load ([[selection]] in agctl.toml). Typed
    # loosely here and narrowed by `selection.build_policy`, because importing `selection`
    # at module scope would close a cycle through this module's own `ConfigError`.
    selection: tuple[object, ...] = ()
    # The live-config home this process resolves (`~/.config/agctl/`). Carried on the Config so
    # every reader resolves through the SAME directory, derived once from the same environment.
    live_config_dir: Path | None = None
    # The layer `toml_path` came from (`config` | `legacy` | `default` | `explicit` | `none`).
    # Reported so a caller can tell a shipped default from an operator's own file.
    toml_layer: str = LAYER_NONE
    # Where the selection policies in `selection` came from (CTL-238): a `Path` when they were
    # read from `~/.config/agctl/selection.toml`, the legacy `$CONTROLLER_HOME/selection.toml`
    # or the shipped `selection.defaults.toml`, or None when `agctl.toml` declared them.
    selection_path: Path | None = None
    selection_layer: str = LAYER_NONE
    # The legacy/shipped-default warning for `selection_path`, EMITTED only when a selector
    # actually consults the policies (CTL-238): every other verb loads the config and would
    # otherwise print a WARN about a file it never read. `None` for a live or explicit file.
    selection_warning: str | None = None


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


# --- the live-config resolver: ONE function every reader chooses a file through --------


@dataclass(frozen=True)
class Source:
    """One named file's resolved location, the LAYER it came from, and that layer's warning.

    `warning` is not merely descriptive: `resolve()` has already EMITTED it when the layer is
    `legacy` or `default`, because a legacy or shipped-default read is a fact the operator must
    be able to see. It is carried here too, so a caller that reports sources can say which
    layer decided without re-deriving the vocabulary.
    """

    path: Path
    layer: str
    warning: str | None = None


def warn_to_stderr(message: str) -> None:
    """The default warning sink: one `[WARN]` line on stderr, never on the data stream.

    stderr keeps `--json` output parseable while a legacy or shipped-default read stays visible;
    a caller with its own sink (a test collecting warnings, a caller rendering them) passes it to
    `resolve`.
    """

    print(f"[WARN] agctl: {message}", file=sys.stderr)


def live_config_dir(env: Mapping[str, str] | None = None, base: Path | None = None) -> Path:
    """The operator's live-config home: `$XDG_CONFIG_HOME/agctl/`, else `~/.config/agctl/`.

    `$XDG_CONFIG_HOME` is read when it is set and non-empty; an unset value is the documented
    default of the XDG Base Directory specification, not a fallback standing in for a fact.
    """

    environment = os.environ if env is None else env
    root = Path.cwd() if base is None else base
    declared = (environment.get(XDG_CONFIG_VAR) or "").strip()
    if declared:
        return expand(declared, root) / CONFIG_DIR_NAME
    user_home = (environment.get(USER_HOME_VAR) or "").strip()
    user_root = expand(user_home, root) if user_home else Path("~").expanduser()
    return Path(os.path.normpath(user_root / ".config" / CONFIG_DIR_NAME))


def shipped_default(name: str) -> Path:
    """The shipped defaults file beside this module.

    `providers.toml` resolves to `providers.defaults.toml`.
    """

    return PACKAGE_DIR / f"{Path(name).stem}{DEFAULTS_SUFFIX}"


def resolve(
    name: str,
    *,
    env: Mapping[str, str] | None = None,
    base: Path | None = None,
    home: Path | None = None,
    live: Path | None = None,
    explicit: str | Path | None = None,
    option: str = "--registry",
    partner: Source | None = None,
    required: bool = True,
    warn: Callable[[str], None] | None = None,
    allow_legacy: bool = True,
) -> Source:
    """Resolve one named file (`providers.toml`, `routes.toml`, `accounts.toml`, `agctl.toml`).

    This is the ONE place a live file is chosen, used by every reader, so the precedence cannot
    drift into a second copy:

    1. the caller's explicit value (`--registry`, `AGCTL_TOML`) — beats everything, as L8 says;
    2. `~/.config/agctl/<name>` — the operator's live-config home, and it WINS;
    3. `$CONTROLLER_HOME/<name>` — the LEGACY location: read, with a WARNING naming the file;
    4. the SHIPPED `<name>.defaults.toml` — read, with a WARNING naming the default used.

    `home` and `live` are the already-derived `$CONTROLLER_HOME` and `~/.config/agctl`; a caller
    that has a `Config` passes them, so nothing is derived twice. A caller that has neither gets
    them derived from `env` and `base`.

    `partner` makes an explicitly named registry take its companion from THAT file's own
    directory: `--registry /x/routes.toml` reads `/x/providers.toml` and refuses by name when it
    is absent. That rule is the explicit arm, never a guess about the live directories.

    `required=True` refuses when no layer holds the file, listing every path tried. With
    `required=False` the absent source is returned with `layer == none` and the legacy candidate
    as its path, so a caller whose absence is meaningful (`agctl.toml`) reports it as absent.
    """

    environment = os.environ if env is None else env
    root = Path.cwd() if base is None else base
    emit = warn_to_stderr if warn is None else warn
    live_dir = live_config_dir(environment, root) if live is None else Path(live)
    legacy_home = (
        expand(environment.get(HOME_VAR) or "~/controller", root) if home is None else Path(home)
    )

    if explicit is not None:
        text = str(explicit).strip()
        if not text:
            raise ConfigError(f"{option}: names no file (the value is empty)")
        return Source(expand(text, root), LAYER_EXPLICIT)

    if partner is not None and partner.layer == LAYER_EXPLICIT:
        anchored = Path(partner.path).parent / name
        if not anchored.is_file():
            raise ConfigError(
                f"{anchored}: file does not exist; {option} named {partner.path} explicitly, so "
                f"its companion {name} is taken from that file's own directory and is never "
                "guessed"
            )
        return Source(anchored, LAYER_EXPLICIT)

    live_file = live_dir / name
    legacy_file = legacy_home / name
    default_file = shipped_default(name)
    # A legacy file that the live-config home SHADOWS is a value nothing reads any more, and
    # silence about it is the same defect as a silently ignored `~/.config/agctl/` value: the
    # operator cannot tell a live override from a dead copy of it.
    shadow = (
        f"{legacy_file} is now SHADOWED by {live_file}: the live-config home wins, so the legacy "
        "copy is read only on a host that has no file there — move it, or delete it, to keep "
        "one value"
    )
    candidates = (
        (live_file, LAYER_CONFIG, shadow if allow_legacy and legacy_file.is_file() else None),
        (
            legacy_file,
            LAYER_LEGACY,
            f"{legacy_file} is the LEGACY controller-home location for {name}; the "
            f"live-config home is {live_dir}, and a file there wins — move this one to "
            f"{live_file} when ready",
        ),
        (
            default_file,
            LAYER_DEFAULT,
            f"{default_file} is the SHIPPED DEFAULT for {name}: it ships with the wheel and is "
            "replaced with every release, so an edit to it is lost — write "
            f"{live_file} to override it",
        ),
    )
    for candidate, layer, warning in candidates:
        if layer == LAYER_LEGACY and not allow_legacy:
            continue
        if candidate.is_file():
            if warning is not None:
                emit(warning)
            return Source(candidate, layer, warning)
    if required:
        tried = "\n".join(f"  {candidate}" for candidate, _, _ in candidates)
        raise ConfigError(
            f"{name}: no live, legacy or shipped-default file exists; looked for:\n{tried}"
        )
    return Source(legacy_file, LAYER_NONE)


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


def _model_price_from(
    raw: object,
    base: "ModelPrice | None",
    path: Path,
    label: str,
) -> ModelPrice:
    """One `[model."<id>"]` table (or a per-provider override) layered over `base` when given."""

    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: {label} must be a table")
    unknown = sorted(set(raw) - MODEL_PRICE_KEYS)
    if unknown:
        raise ConfigError(f"{path}: {label} has unknown key(s): {', '.join(unknown)}")
    table: dict[str, object] = {}
    if base is not None:
        table.update(
            {
                "input": base.input,
                "output": base.output,
                "cache_read": base.cache_read,
                "factor": base.factor,
            }
        )
        if base.cache_write is not None:
            table["cache_write"] = base.cache_write
            table["write_fraction"] = base.write_fraction
    table.update(raw)
    missing = sorted(MODEL_PRICE_REQUIRED - set(table))
    if missing:
        raise ConfigError(f"{path}: {label} is missing required key(s): {', '.join(missing)}")
    input_rate = _number(table["input"], path, label, "input")
    output_rate = _number(table["output"], path, label, "output")
    cache_read = _number(table["cache_read"], path, label, "cache_read")
    factor = _number(table.get("factor", 1.0), path, label, "factor")
    if factor <= 0:
        raise ConfigError(f"{path}: {label}.factor must be a positive number")
    cache_write = None
    if "cache_write" in table:
        cache_write = _number(table["cache_write"], path, label, "cache_write")
        if "write_fraction" not in table or table["write_fraction"] is None:
            raise ConfigError(f"{path}: {label}.write_fraction is required when cache_write is set")
    write_fraction = None
    if "write_fraction" in table and table["write_fraction"] is not None:
        write_fraction = _fraction(table["write_fraction"], path, label, "write_fraction")
        if write_fraction > 0 and cache_write is None:
            raise ConfigError(f"{path}: {label}.write_fraction requires cache_write")
        if cache_write is None:
            write_fraction = None
    return ModelPrice(
        input=input_rate,
        output=output_rate,
        cache_read=cache_read,
        cache_write=cache_write,
        write_fraction=write_fraction,
        factor=factor,
    )


def _model_tables(
    raw_models: object,
    raw_providers: object,
    path: Path,
    models: Mapping[str, ModelPrice],
    providers: Mapping[str, Mapping[str, ModelPrice]],
) -> tuple[dict[str, ModelPrice], dict[str, dict[str, ModelPrice]]]:
    """Layer `[model."<id>"]` and `[provider."<p>".model."<id>"]` tables over the given bases."""

    merged_models = dict(models)
    merged_providers = {name: dict(entries) for name, entries in providers.items()}
    if raw_models is not None:
        if not isinstance(raw_models, dict):
            raise ConfigError(
                f'{path}: [model] must be a table of [model."<id>"] entries, found '
                f"{type(raw_models).__name__}"
            )
        for model_id, raw in raw_models.items():
            if not isinstance(model_id, str) or not model_id.strip():
                raise ConfigError(f"{path}: [model] entry id must be a non-empty string")
            label = f'[model."{model_id}"]'
            merged_models[model_id] = _model_price_from(raw, merged_models.get(model_id), path, label)
    if raw_providers is not None:
        if not isinstance(raw_providers, dict):
            raise ConfigError(
                f'{path}: [provider] must be a table of [provider."<p>".model."<id>"] entries, '
                f"found {type(raw_providers).__name__}"
            )
        for provider_name, body in raw_providers.items():
            if not isinstance(provider_name, str) or not provider_name.strip():
                raise ConfigError(f"{path}: [provider] entry id must be a non-empty string")
            if not isinstance(body, dict) or set(body) != {MODEL_TABLE}:
                raise ConfigError(
                    f'{path}: [provider."{provider_name}"] must contain only a '
                    f'[provider."{provider_name}".model."<id>"] table'
                )
            body_models = body[MODEL_TABLE]
            if not isinstance(body_models, dict):
                raise ConfigError(
                    f'{path}: [provider."{provider_name}".model] must be a table of '
                    'model-id entries, found ' + type(body_models).__name__
                )
            entries = merged_providers.setdefault(provider_name, {})
            for model_id, raw in body_models.items():
                if not isinstance(model_id, str) or not model_id.strip():
                    raise ConfigError(
                        f'{path}: [provider."{provider_name}".model] entry id must be a non-empty string'
                    )
                label = f'[provider."{provider_name}".model."{model_id}"]'
                base = merged_models.get(model_id) or entries.get(model_id)
                entries[model_id] = _model_price_from(raw, base, path, label)
    return merged_models, merged_providers


def _load_models(source: Source) -> ModelTable:
    """Read one resolved `models.toml` (layered: live > legacy > shipped default)."""

    path = source.path
    if source.layer == LAYER_NONE or not path.is_file():
        return ModelTable(source=path)
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path}: cannot be read as TOML ({error})") from None
    unknown_top = sorted(set(document) - {"schema_version", MODEL_TABLE, PROVIDER_TABLE})
    if unknown_top:
        raise ConfigError(f"{path}: top level names unknown key(s): {', '.join(unknown_top)}")
    version = document.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version != MODELS_SCHEMA_VERSION:
        raise ConfigError(
            f"{path}: schema_version must be {MODELS_SCHEMA_VERSION}, found {version!r}"
        )
    models, providers = _model_tables(
        document.get(MODEL_TABLE), document.get(PROVIDER_TABLE), path, {}, {}
    )
    return ModelTable(source=path, models=models, providers=providers, layer=source.layer)


def _role_profile(
    raw: object, position: int, path: Path, models: ModelTable | None
) -> tuple[RoleProfile, bool]:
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
    history_miss_fraction = _fraction(
        raw["history_miss_fraction"], path, label, "history_miss_fraction"
    )

    provider = None
    if "provider" in raw:
        provider = _text(raw["provider"], path, label, "provider")

    repeated = sorted(PROFILE_PRICE_KEYS & set(raw))
    price = models.resolve(model, provider) if models is not None else None
    if price is not None and repeated:
        raise ConfigError(
            f"{path}: {label} repeats price key(s) {', '.join(repeated)} for model {model!r}, "
            f"which {models.source} prices in [model.\"{model}\"]; remove the price keys from "
            "the profile — one price for one model has one home (override the model table, or "
            "name a provider override there)"
        )
    from_table = price is not None
    if price is None:
        if not repeated:
            source = models.source if models is not None else "(no models.toml layer was read)"
            raise ConfigError(
                f"{path}: {label} model {model!r} has no price: {source} declares no "
                f'[model."{model}"] entry (and no per-provider override for it), and {label} '
                f"gives no explicit price; add [model.\"{model}\"] to models.toml or explicit "
                f"fresh/cache_read/output keys to {label}"
            )
        missing_prices = sorted({"fresh", "cache_read", "output"} - set(raw))
        if missing_prices:
            raise ConfigError(
                f"{path}: {label} gives an explicit price for model {model!r}, which no "
                f"models.toml table declares, but is missing required key(s): "
                f"{', '.join(missing_prices)}"
            )
        fresh = _number(raw["fresh"], path, label, "fresh")
        cache_read = _number(raw["cache_read"], path, label, "cache_read")
        output = _number(raw["output"], path, label, "output")
        cache_write = None
        if "cache_write" in raw:
            cache_write = _number(raw["cache_write"], path, label, "cache_write")
            if "write_fraction" not in raw:
                raise ConfigError(
                    f"{path}: {label}.write_fraction is required when cache_write is set"
                )
        write_fraction = None
        if "write_fraction" in raw:
            write_fraction = _fraction(raw["write_fraction"], path, label, "write_fraction")
            if write_fraction > 0 and cache_write is None:
                raise ConfigError(f"{path}: {label}.write_fraction requires cache_write")
        price = ModelPrice(
            input=fresh,
            output=output,
            cache_read=cache_read,
            cache_write=cache_write,
            write_fraction=write_fraction,
        )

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

    return (
        RoleProfile(
            id=profile_id,
            role=role,
            model=model,
            effort=effort,
            context_window=context_window,
            output_reserve=output_reserve,
            history_miss_fraction=history_miss_fraction,
            price=price,
            provider=provider,
            compact_hint_percent=hint,
        ),
        from_table,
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
    get_models: Callable[[], ModelTable] | None = None,
) -> tuple[
    tuple[Path, ...],
    ContextSettings,
    tuple[RoleProfile, ...],
    tuple[object, ...],
    ModelTable | None,
    bool,
]:
    """Read strict runs, context, role-profile, model and selection settings from ``agctl.toml``.

    `get_models` is called lazily: only a file that actually carries `[[role_profile]]` or
    inline `[model]`/`[provider]` tables resolves `models.toml`, so a plain `agctl.toml`
    never warns about a shipped default it did not use. The last flag is `used_table_price`
    (a profile took its price from the model table rather than inline).
    """

    if not path.is_file():
        return (), ContextSettings(), (), (), None, False
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path}: cannot be read as TOML ({error})") from None
    unknown_top = sorted(
        set(document) - {"runs", "context", "role_profile", "selection", MODEL_TABLE, PROVIDER_TABLE}
    )
    if unknown_top:
        raise ConfigError(f"{path}: top level names unknown key(s): {', '.join(unknown_top)}")

    wants_models = any(
        key in document for key in ("role_profile", MODEL_TABLE, PROVIDER_TABLE)
    )
    models = get_models() if (wants_models and get_models is not None) else None
    # Inline `[model."<id>"]` / `[provider."<p>".model."<id>"]` tables layer OVER the resolved
    # models.toml, so a profile resolves against the final merged price table.
    if MODEL_TABLE in document or PROVIDER_TABLE in document:
        merged_models, merged_providers = _model_tables(
            document.get(MODEL_TABLE),
            document.get(PROVIDER_TABLE),
            path,
            models.models if models is not None else {},
            models.providers if models is not None else {},
        )
        models = ModelTable(
            source=models.source if models is not None else path,
            models=merged_models,
            providers=merged_providers,
            layer=models.layer if models is not None else LAYER_CONFIG,
        )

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
    used_table_price = False
    profiles_built: list[RoleProfile] = []
    for index, item in enumerate(profiles_raw, 1):
        profile, from_table = _role_profile(item, index, path, models)
        profiles_built.append(profile)
        used_table_price = used_table_price or from_table
    profiles = tuple(profiles_built)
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
    return legacy, context, profiles, selections, models, used_table_price


def _read_selection_file(path: Path) -> tuple[object, ...]:
    """Read one resolved `selection.toml`: `[[selection]]` policies, strictly.

    The roles must be unique here for the same reason `_read_toml` refuses a duplicate: a
    role with two policies would force the selector to guess which one the controller meant.
    """

    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path}: cannot be read as TOML ({error})") from None
    unknown_top = sorted(set(document) - {"schema_version", "selection"})
    if unknown_top:
        raise ConfigError(f"{path}: top level names unknown key(s): {', '.join(unknown_top)}")
    version = document.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version != SELECTION_SCHEMA_VERSION:
        raise ConfigError(
            f"{path}: schema_version must be {SELECTION_SCHEMA_VERSION}, found {version!r}"
        )
    selection_raw = document.get("selection", [])
    if not isinstance(selection_raw, list):
        raise ConfigError(f"{path}: [[selection]] must be an array of tables")
    selections = tuple(
        _selection_table(item, index, path) for index, item in enumerate(selection_raw, 1)
    )
    roles = [getattr(policy, "role") for policy in selections]
    if len(roles) != len(set(roles)):
        duplicate_role = next(role for role in roles if roles.count(role) > 1)
        raise ConfigError(
            f"{path}: [[selection]].role duplicates the policy role {duplicate_role!r}"
        )
    if not selections:
        raise ConfigError(f"{path}: declares no [[selection]] policy")
    return selections


def selection_policies(config: Config) -> tuple[object, ...]:
    """The `[[selection]]` policies a selector will rank, WARNing when a default supplied them.

    `load()` RESOLVES the selection file (so a malformed one refuses every verb), but its
    legacy/shipped-default warning is emitted HERE, when a selector actually consults the
    policies: every other verb loads the config and would otherwise complain about a file it
    never read (CTL-238).
    """

    if config.selection_warning is not None:
        warn_to_stderr(config.selection_warning)
    return config.selection


def load(env: Mapping[str, str] | None = None, *, cwd: Path | None = None) -> Config:
    """Resolve the read inputs from ``env`` (default ``os.environ``) and the caller's cwd."""

    environment = os.environ if env is None else env
    base = Path.cwd() if cwd is None else Path(cwd)

    home = expand(environment.get(HOME_VAR) or "~/controller", base)
    # Derived ONCE: the resolver and the reported field must not be two spellings of one path.
    config_home = live_config_dir(environment, base)

    runs: list[Path] = []
    configured = environment.get(RUNS_VAR)
    if configured:
        runs.append(expand(configured, base))
    runs.append(home / "runs")
    runs.extend(Path("~").expanduser() / name for name in LEGACY_RUNS_DIRS)

    toml_source = resolve(
        TOML_NAME,
        env=environment,
        base=base,
        home=home,
        live=config_home,
        explicit=environment.get(TOML_VAR) or None,
        option=TOML_VAR,
        required=False,
    )
    toml_path = toml_source.path
    if toml_source.layer == LAYER_EXPLICIT and not toml_path.is_file():
        # The caller named a file that has no other source: absence is a configuration
        # error, never silently "no settings".
        raise ConfigError(f"{TOML_VAR}={environment.get(TOML_VAR)}: file does not exist")
    # `models.toml` resolves through the SAME resolver when a profile or an inline model table
    # needs it; its shipped-default/legacy warning is emitted only when a profile actually took
    # its price from the table (a profile carrying explicit prices for an unlisted model does
    # not use the table, so it gets no warning about one).
    model_warnings: list[str] = []

    def get_models() -> ModelTable:
        source = resolve(
            MODELS_NAME,
            env=environment,
            base=base,
            home=home,
            live=config_home,
            required=False,
            warn=model_warnings.append,
        )
        return _load_models(source)

    legacy, context, profiles, selections, models, used_table_price = _read_toml(
        toml_path, get_models
    )
    # CTL-238: a fresh install carries no `agctl.toml`, and `agctl select --role <role>` still
    # must resolve a policy. The policies therefore live in their own resolved defaults file
    # (`selection.defaults.toml`, read through the ONE resolver: live > legacy > shipped, each
    # non-live layer WARNed), and ANY `[[selection]]` in `agctl.toml` replaces the file whole.
    selection_path: Path | None = None
    selection_layer = LAYER_NONE
    selection_warning: str | None = None
    if not selections:
        selection_warnings: list[str] = []
        selection_source = resolve(
            SELECTION_NAME,
            env=environment,
            base=base,
            home=home,
            live=config_home,
            warn=selection_warnings.append,
        )
        selections = _read_selection_file(selection_source.path)
        selection_path = selection_source.path
        selection_layer = selection_source.layer
        selection_warning = selection_warnings[0] if selection_warnings else None
    if used_table_price:
        for warning in model_warnings:
            warn_to_stderr(warning)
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
        model_prices=models,
        selection=selections,
        live_config_dir=config_home,
        toml_layer=toml_source.layer,
        selection_path=selection_path,
        selection_layer=selection_layer,
        selection_warning=selection_warning,
    )
