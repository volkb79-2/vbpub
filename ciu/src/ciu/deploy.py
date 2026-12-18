#!/usr/bin/env python3
"""CIU v2 deployment orchestrator (``ciu-deploy``) — S7 / S10.2 / S10.3.

This is the P10 rewrite of the v1 3350-line ``deploy.py``. It is a thin v2
orchestrator over the already-landed building blocks; it owns *no* config /
secret / compose logic of its own:

  - config load + merge ........ config_model.render_global_chain / render_stack
  - host profiles .............. deploy_pkg.profiles (S7.4 / S7.5 / S7.5a)
  - phase ordering + selection . deploy_pkg.phases (S7.1 / S7.2)
  - per-stack execution ........ engine.main_execution (in-process, S8.3)
  - health gate ................ deploy_pkg.health (S7.7 / S7.8)
  - secret directive discovery . secrets.directives (S4 / S7.6 vault preflight)
  - vault address/token ........ secrets.providers (S4.16)
  - registry auth .............. deploy_pkg.registry (S7.9)
  - governance slice checks .... governance.check_slice_unit (D-G9 / S15.8)
  - all subprocess use ......... procutil.run_cmd / procutil.docker

Spec contracts enforced here:

  - S7.3  a failed stack start fails the phase: remaining services in the
          phase and all later phases are skipped; exit 1; ``--ignore-errors``
          keeps going but the final exit is still 1.
  - S7.5  ``[deploy.groups]`` / ``--groups`` do NOT exist; the validator
          (profiles.reject_groups) aborts with a pointer to profiles.
  - S7.6  vault preflight before any phase runs.
  - S7.7  health gate: pending FAILS; ``no-healthcheck`` is a warning.
  - S7.8  container lookups use anchored name filters, never substrings.
  - S10.3 exit codes: 0 ok · 1 runtime · 2 config/validation · 3 env/bootstrap.
  - S15.G9-1 governance slice preflight: a named, non-default cgroup slice
          must exist on the host (systemd) before any phase runs, else the
          container would silently run unbounded (D-G9 check 1).

Discipline (S7.3 / S8.4): no ``sys.exit`` inside actions — every action
returns an int; ``main()`` is the single exit point and maps exceptions to the
S10.3 taxonomy via engine._exit_code_for. No ``os.environ`` mutation (profile
env_overrides flow into the env dict handed to stacks), no ``eval``.
"""

from __future__ import annotations

from .cli_utils import CiuArgumentParser, build_up_action_parent

import argparse
import json
import os
import re
import shlex
import sys
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Optional

from . import config_model
from . import diagnose
from . import engine
from . import governance as governance_mod
from . import hosts as hosts_pkg
from . import mode_record
from . import procutil
from . import selection_record
from . import warn_policy
from . import worktree as worktree_pkg
# CIU-215: the helper moved to worktree.py so the engine need not import deploy;
# the module-level name stays patchable for `_is_worktree_instance`'s callers.
from .worktree import is_linked_git_worktree as _is_linked_git_worktree
from .cli_utils import get_cli_version
from .config_constants import (
    GLOBAL_CONFIG_DEFAULTS,
    GLOBAL_CONFIG_INSTANCE_OVERRIDES,
    GLOBAL_CONFIG_RENDERED,
    INSTANCE_GENERATED_FACTS,
    CIU_COMPOSE_OUTPUT,
    SHIPPED_COMPOSE,
    STACK_CONFIG_DEFAULTS,
    STACK_CONFIG_RENDERED,
    WORKSPACE_ENV,
)
from .deploy_pkg import health as health_pkg
from .deploy_pkg import phases as phases_pkg
from .deploy_pkg import profiles as profiles_pkg
from .deploy_pkg import registry as registry_pkg
from .secrets import directives as secret_directives
from .secrets.providers import (
    VaultError,
    resolve_vault_token,
    vault_addr_from_config,
)
from .workspace_env import (
    REQUIRED_KEYS_CORE,
    WorkspaceEnvError,
    bootstrap_env_init,
    bootstrap_workspace_env,
    refuse_offline_gid,
    enforce_standalone_root,
    ensure_workspace_network,
    generated_facts_path,
    read_generated_facts,
    resolve_env_root,
)

# Pseudo-phase key used to append a profile's extra ``stacks`` after the
# numbered phases (S7.4). It sorts last by construction (see _build_selection).
EXTRA_STACKS_KEY = "profile_extra_stacks"


# ===========================================================================
# Logging helpers ([INFO]/[ERROR]/... prefixes, matching the rest of CIU)
# ===========================================================================


def info(msg: str) -> None:
    print(f"[INFO] {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"[WARN] {msg}", flush=True)


def error(msg: str) -> None:
    """Print an error. Per S7.3 this NEVER exits — actions return an int."""
    print(f"[ERROR] {msg}", flush=True)


def success(msg: str) -> None:
    print(f"[SUCCESS] {msg}", flush=True)


# ===========================================================================
# Small parsers / formatting helpers
# ===========================================================================

_DURATION_RE = re.compile(r"^\s*(\d+)\s*([smh]?)\s*$", re.IGNORECASE)
_DURATION_UNITS = {"": 1, "s": 1, "m": 60, "h": 3600}


def parse_duration_seconds(value: str) -> float:
    """Strict form of CIU's ONE duration grammar: ``"30s"``/``"2m"``/``"24h"``/
    ``"45"`` (bare = seconds) -> seconds.

    :func:`_seconds` is the LENIENT wrapper used for config values that have a
    sane fallback; a duration typed on the command line has none, so it needs
    a form that refuses instead of silently substituting a default. Both share
    this single grammar so the two can never drift apart (S16.9's
    ``ciu worktree lease --extend`` is the first caller of the strict form).
    """
    m = _DURATION_RE.match(value)
    if not m:
        raise ValueError(
            f"not a duration: {value!r} (expected an integer optionally "
            "suffixed with 's', 'm' or 'h', e.g. '24h')"
        )
    return float(int(m.group(1)) * _DURATION_UNITS[m.group(2).lower()])


def _seconds(value: object, default: float = 30.0) -> float:
    """Parse a duration into seconds.

    Accepts an int/float (seconds) or a string like ``"30s"`` / ``"2m"`` /
    ``"45"`` (bare = seconds). The v1 config used strings such as ``"30s"``.
    Unparseable values fall back to *default* with a warning.
    """
    if isinstance(value, bool):  # bool is an int subclass — reject explicitly
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return parse_duration_seconds(value)
        except ValueError:
            pass
    warn(f"could not parse duration {value!r}; using {default:g}s")
    return default


def container_name(config: dict, service_name: str) -> str:
    """``{project}-{env_tag}-{service_name}`` (S7.7 / S7.8 naming convention).

    project / env_tag come from the (profile-resolved) config's
    ``deploy.project_name`` / ``deploy.environment_tag``.
    """
    deploy_cfg = config.get("deploy", {})
    project = deploy_cfg.get("project_name")
    env_tag = deploy_cfg.get("environment_tag")
    if not project:
        raise ValueError("[ERROR] deploy.project_name not set in config")
    if not env_tag:
        raise ValueError("[ERROR] deploy.environment_tag not set in config")
    return f"{project}-{env_tag}-{service_name}"


# ===========================================================================
# Config + profile loading (S7.4 / S7.5)
# ===========================================================================


def resolve_repo_root(
    define_root: Optional[Path], start_dir: Optional[Path] = None,
) -> Path:
    """Resolve the nearest CIU root; ambient ``REPO_ROOT`` is never a selector."""
    from .workspace import CiuWorkspaceError, resolve_ciu_root

    try:
        return resolve_ciu_root(start_dir or Path.cwd(), root_folder=define_root)
    except CiuWorkspaceError as exc:
        raise WorkspaceEnvError(str(exc)) from exc


def load_global_config(
    repo_root: Path,
    *,
    write_rendered: bool = True,
    environ: Optional[dict[str, str]] = None,
) -> dict:
    """Render the global chain ONCE per invocation (S3.3, working_dir=repo_root).

    Then reject [deploy.groups] (S7.5) so the operator gets the profiles
    pointer immediately at config load.

    ``environ`` (CIU-168) renders against that mapping instead of the process
    environment; the remote verbs use it to supply placeholders for the control
    host's machine facts, which a push to another host never consumes.
    """
    render_kwargs: dict = {}
    if not write_rendered:
        render_kwargs["write_rendered"] = False
    if environ is not None:
        render_kwargs["environ"] = environ
    global_cfg = config_model.render_global_chain(repo_root, repo_root, **render_kwargs)
    profiles_pkg.reject_groups(global_cfg)
    return global_cfg


def resolve_profiles(
    global_cfg: dict,
    names: Optional[list[str]],
    *,
    environ: Optional[dict[str, str]] = None,
) -> profiles_pkg.Profile:
    """Resolve profiles: CLI, then worktree-local config, then legacy env."""
    if not names:
        ciu = global_cfg.get("ciu", {})
        instance = ciu.get("instance", {}) if isinstance(ciu, dict) else {}
        configured = instance.get("service_profiles") if isinstance(instance, dict) else None
        if configured is not None:
            if not isinstance(configured, list) or not configured or any(
                not isinstance(item, str) or not item.strip() for item in configured
            ):
                raise ValueError(
                    "[S16] ciu.instance.service_profiles must be a non-empty string array"
                )
            names = [item.strip() for item in configured]
            if len(set(names)) != len(names):
                raise ValueError(
                    "[S16] ciu.instance.service_profiles contains a duplicate"
                )
    return profiles_pkg.resolve_profiles(global_cfg, names, env=environ)


def profile_env(
    profile: profiles_pkg.Profile,
    *,
    environ: Optional[dict[str, str]] = None,
) -> dict:
    """Build the env dict handed to stacks: os.environ + profile.env_overrides.

    S7.4 — env_overrides are applied to a COPY of os.environ, never mutated in
    place (no os.environ mutation rule).
    """
    env = dict(os.environ if environ is None else environ)
    for k, v in profile.env_overrides.items():
        env[k] = str(v)
    return env


# ===========================================================================
# Selection (S7.1 / S7.2 / S7.4) — phases ∩ --phases, plus extra_stacks
# ===========================================================================


def _phase_filter(profile: profiles_pkg.Profile, cli_phases: Optional[set[str]]) -> Optional[set[str]]:
    """Intersect profile.phase_keys with the --phases CLI filter (both optional).

    Returns None when neither restricts (= all phases), else the intersection.
    """
    keys = profile.phase_keys
    if keys is None and cli_phases is None:
        return None
    if keys is None:
        return set(cli_phases)
    if cli_phases is None:
        return set(keys)
    return set(keys) & set(cli_phases)


def build_selection(
    profile: profiles_pkg.Profile,
    cli_phases: Optional[set[str]] = None,
) -> list[dict]:
    """Build the ordered list of stacks to act on (S7.1 numeric order, S7.4).

    Reads everything from ``profile.config`` (the profile-resolved global
    config). Each returned entry is::

        {phase_num, phase_key, path, name, service}

    where *service* is the raw service dict ({path, name, enabled, profiles?,
    env_overrides?}). Numbered phases come first in numeric order (S7.1);
    profile.extra_stacks (S7.4) are appended afterwards as a pseudo-phase
    (key=EXTRA_STACKS_KEY) so admins get a documented, deterministic ordering:
    **numbered phases, then profile `stacks`**.
    """
    deploy_cfg = profile.config.get("deploy", {})
    phases_cfg = deploy_cfg.get("phases", {})
    control = deploy_cfg.get("control", {})
    pfilter = _phase_filter(profile, cli_phases)

    selection: list[dict] = []
    for phase_num, phase_key, svc in phases_pkg.iter_enabled_services(
        phases_cfg, control=control, phase_filter=pfilter
    ):
        selection.append(
            {
                "phase_num": phase_num,
                "phase_key": phase_key,
                "path": svc["path"],
                "name": svc.get("name") or Path(svc["path"]).name,
                "service": svc,
            }
        )

    # profile.stacks → appended last, ONE pseudo-phase PER STACK in list order
    # (S7.4). Distinct phase keys make the deploy loop's per-phase provisioning
    # probe run just-in-time for each stack — a shared pseudo-phase probed all
    # extra stacks' requires up-front, which can never pass when one profile
    # stack provides what a later one requires (e.g. db-core → db-init on a
    # greenfield up). Profile stack ORDER is therefore meaningful.
    selected_paths = {entry["path"] for entry in selection}
    extra_index = 0
    for stack_path in profile.extra_stacks:
        # A profile stack supplements the numbered phases; it must not cause
        # the same stack to run twice when a selected phase already owns it.
        # Profile composition deduplicates across profiles, but retain this
        # defensive boundary for manually-constructed Profile values too.
        if stack_path in selected_paths:
            continue
        selection.append(
            {
                # Large increasing ints (not a shared float('inf')): they sort
                # after every numbered phase AND stay strictly ordered among
                # themselves, so the S7.6 vault-ordering check ("vault in an
                # EARLIER phase") works inside a stacks-only profile too.
                "phase_num": 1_000_000 + extra_index,
                "phase_key": f"{EXTRA_STACKS_KEY}:{extra_index}",
                "path": stack_path,
                "name": Path(stack_path).name,
                "service": {"path": stack_path, "name": Path(stack_path).name, "enabled": True},
            }
        )
        selected_paths.add(stack_path)
        extra_index += 1
    return selection


def group_by_phase(selection: list[dict]) -> list[tuple[str, list[dict]]]:
    """Group a selection into ordered (phase_key, [entries]) pairs (S7.1)."""
    grouped: list[tuple[str, list[dict]]] = []
    for entry in selection:
        if grouped and grouped[-1][0] == entry["phase_key"]:
            grouped[-1][1].append(entry)
        else:
            grouped.append((entry["phase_key"], [entry]))
    return grouped


def render_selected_stacks(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    ciu_context: Optional[dict] = None,
) -> dict[str, dict]:
    """Render ciu.toml for every selected stack ONCE (S3.4, preserve_state).

    Returns ``{stack_path_str: rendered_stack_config}``. The renders are reused
    by the vault preflight (S7.6) and by ``--render-toml``. Uses
    ``profile.config`` as the global context (topology_overrides applied).
    """
    rendered: dict[str, dict] = {}
    for entry in selection:
        rel = entry["path"]
        if rel in rendered:
            continue
        # Shipped stacks (S8.6) have no CIU config to render; skip them so
        # --render-toml and the vault preflight (S7.6) don't choke on a
        # missing ciu.defaults.toml.j2.
        if phases_pkg.service_shipped(entry["service"]):
            continue
        stack_dir = (repo_root / rel).resolve()
        # CIU-244: a stack directory that carries only the GENERATED files has
        # nothing to re-render, and `render_stack` would fail with a bare
        # `FileNotFoundError` naming one filename. Name the situation instead:
        # this is what a converted compose stack looks like when only the
        # renders were kept, and it goes stale silently because every later
        # verb reads those renders as if they were source.
        if not (stack_dir / STACK_CONFIG_DEFAULTS).is_file():
            generated = sorted(
                name
                for name in (STACK_CONFIG_RENDERED, CIU_COMPOSE_OUTPUT)
                if (stack_dir / name).is_file()
            )
            if generated:
                raise ValueError(
                    f"[CIU-244] selected stack {rel!r} is a RENDERED-ONLY stack "
                    f"directory: it holds {', '.join(generated)} (GENERATED "
                    "outputs) and no "
                    f"{STACK_CONFIG_DEFAULTS} (the committed SOURCE template "
                    "that every render reads). Renders are gitignored and are "
                    "rewritten from source on every run, so this stack cannot "
                    "be re-rendered and would go stale. Add the source files: "
                    f"{STACK_CONFIG_DEFAULTS} (required) and, if you want a "
                    "compose render at all, the compose template beside it; "
                    "then delete the stale renders and run `ciu check --dir .`."
                )
        rendered[rel] = config_model.render_stack(
            stack_dir,
            global_config=profile.config,
            preserve_state=True,
            ciu_context=ciu_context,
        )
    return rendered


def _explicit_stack_relative(repo_root: Path, selector: str) -> str:
    """An explicit ``--dir`` as a repo-relative stack path, or the ``[S10]`` refusal.

    CIU-246/CIU-242 (R1): the ONE place an explicit path is measured against the
    CIU root, so ``down --dir``, ``clean --dir`` and ``status --dir`` refuse a
    path outside this root with one identical message instead of three
    near-copies. The selector may be absolute (a CLI-resolved ``--dir``) or
    already repo-relative (a direct caller).
    """
    repo_root = Path(repo_root).resolve()
    candidate = Path(selector)
    candidate = (
        candidate.resolve() if candidate.is_absolute() else (repo_root / candidate).resolve()
    )
    try:
        return candidate.relative_to(repo_root).as_posix()
    except ValueError as exc:
        raise ValueError(
            f"[S10] --dir {selector!r} must select a stack below CIU root {repo_root}"
        ) from exc


def _explicit_stack_entry(repo_root: Path, selector: str) -> dict:
    """The ONE-entry selection an explicitly spelled ``--dir`` names (R1).

    CIU-246/CIU-242: an explicit path IS an explicit one-stack selection. The
    profile is what a BARE invocation deploys; it is not an authority over a
    path the caller spelled out by hand, so a stack the active profile omits is
    still selectable — and must therefore also be stoppable, cleanable and
    reportable.

    The entry is measured on disk, never guessed: a directory holding the
    committed ``docker-compose.yml`` and no CIU stack defaults is a SHIPPED
    stack (S8.5), which has no render inputs, and both
    :func:`resolve_identities` and :func:`action_clean` branch on that flag.
    """
    stack_dir = (repo_root / selector).resolve()
    if not stack_dir.is_dir():
        raise ValueError(
            f"[S10] --dir {selector!r} names no stack directory below CIU root "
            f"{repo_root}: {stack_dir} does not exist"
        )
    name = Path(selector).name
    service: dict = {"path": selector, "name": name, "enabled": True}
    if not (stack_dir / STACK_CONFIG_DEFAULTS).is_file() and (
        stack_dir / SHIPPED_COMPOSE
    ).is_file():
        service["shipped"] = True
    return {
        # A pseudo-phase keeps the entry shape every consumer already reads; one
        # explicit stack has no declared phase of its own.
        "phase_num": 0,
        "phase_key": "explicit",
        "path": selector,
        "name": name,
        "service": service,
    }


def single_stack_selection(
    repo_root: Path, selector: str, profile: profiles_pkg.Profile,
) -> list[dict]:
    """The ONE-entry selection an explicit ``--dir`` names (CIU-242, R1).

    Shared by ``clean --dir`` and the ``status --dir`` report so the three
    ``--dir`` verbs cannot disagree about what ``--dir`` selects: they all
    resolve it here, through the same ``[S10]`` refusal for a path outside the
    root that ``down --dir`` uses.
    """
    repo_root = Path(repo_root).resolve()
    return _resolve_identity_stack_paths(
        repo_root,
        build_selection(profile),
        _explicit_stack_relative(repo_root, selector),
        explicit=True,
    )


def _resolve_identity_stack_paths(
    repo_root: Path, selection: list[dict], selector: str | None, *,
    explicit: bool = False,
) -> list[dict]:
    """Resolve an optional ``ciu resolve --stack`` selector exactly.

    A full repo-relative path is preferred. A basename is accepted only when
    it names one selected stack; ambiguous basenames are never guessed.

    *explicit* (CIU-246/CIU-242, R1) says the selector came from an explicit
    ``--dir``: an exact match still wins — it carries the profile's own
    ``shipped``/phase facts for that stack — and a path the selection does not
    list becomes a ONE-entry selection from the stack directory on disk instead
    of the ``[S18]`` refusal. ``explicit`` False keeps the selection-only
    contract for the selection-sweeping callers (``ciu resolve --stack``, and a
    ``--phases``-narrowed teardown), which must keep refusing.
    """
    if selector is None:
        return list(selection)
    wanted = Path(selector)
    if wanted.is_absolute():
        try:
            selector = wanted.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError as exc:
            raise ValueError(
                f"[S18] --stack {selector!r} is outside repo root {repo_root}"
            ) from exc
    selector = selector.strip("/")
    exact = [entry for entry in selection if entry["path"] == selector]
    if exact:
        return exact
    if explicit:
        return [_explicit_stack_entry(repo_root, selector)]
    if "/" not in selector:
        matches = [
            entry for entry in selection
            if Path(entry["path"]).name == selector
        ]
        if len(matches) > 1:
            raise ValueError(
                f"[S18] --stack {selector!r} matches multiple selected stacks: "
                + ", ".join(sorted(entry["path"] for entry in matches))
            )
        if len(matches) == 1:
            return matches
    raise ValueError(
        f"[S18] --stack {selector!r} is not in the current deploy selection; "
        "use a selected repo-relative stack path or pass --profile for an "
        "optional stack"
    )


def resolve_identities(
    repo_root: Path,
    *,
    stack: str | None = None,
    service: str | None = None,
    profiles: list[str] | None = None,
    phases: set[str] | None = None,
    live: bool = False,
    render_environ: dict[str, str] | None = None,
    require_closed_image_map: bool = False,
    image_map_only: bool = False,
    explicit: bool = False,
) -> dict:
    """Resolve rendered service identity facts without writing files.

    This is CIU-118's v7 counterpart to v8's ``[resolved.identities]``. It
    renders the selected configuration in memory; ``profiles`` select the
    same composition as ``ciu up`` (or the ordinary configured/ambient
    selection is used) and ``phases`` (``{"phase_1", ...}``, as
    :func:`_parse_phase_filter` returns) narrow it like ``--phases``. It consults Docker only for ``live=True``. The
    returned document deliberately groups services by
    repo-relative stack path so duplicate service keys in different stacks
    remain unambiguous.

    ``explicit`` (CIU-246) says ``stack`` came from an explicit ``--dir``, so it
    is an explicit ONE-stack selection rather than a selector over the profile
    selection (R1). It is honoured only when no ``--phases`` narrowing was
    requested: a caller that ALSO typed ``--phases`` asked for a NARROWER
    teardown, and a narrowed teardown never widens to a stack those phases omit
    (CIU-214), so that case keeps the ``[S18]`` refusal.
    """
    from . import composefile, image_isolation
    from .config_constants import CIU_COMPOSE_TEMPLATE, SHIPPED_COMPOSE
    from .workspace_env import read_generated_facts

    repo_root = Path(repo_root).resolve()
    if render_environ is None:
        global_config = load_global_config(repo_root, write_rendered=False)
        profile = resolve_profiles(global_config, profiles)
    else:
        global_config = config_model.render_global_chain(
            repo_root,
            repo_root,
            write_rendered=False,
            environ=render_environ,
        )
        profiles_pkg.reject_groups(global_config)
        profile = resolve_profiles(global_config, profiles, environ=render_environ)
    selection = build_selection(profile) if phases is None else build_selection(profile, phases)
    selected = _resolve_identity_stack_paths(
        repo_root, selection, stack, explicit=explicit and phases is None,
    )
    ciu_context = profiles_pkg.render_ciu_context(profile, selection)

    facts: dict[str, str] = {}
    facts_path = repo_root / INSTANCE_GENERATED_FACTS
    if facts_path.exists():
        # A query is read-only. An outdated identity must be migrated by the
        # explicit env-generation path, which checks live Docker ownership.
        facts = read_generated_facts(repo_root, allow_repair=False)

    deployment = profile.config.get("deploy", {})
    network = deployment.get("network_name") or facts.get("network")
    if not isinstance(network, str) or not network:
        if not image_map_only:
            raise ValueError(
                "[S18] this instance has no declared network identity; set "
                "deploy.network_name or run `ciu env generate`"
            )
        network = None
    physical_root = facts.get("physical_repo_root")
    environment = profile_env(profile, environ=render_environ)
    identities: dict[str, dict[str, dict]] = {}

    for entry in selected:
        rel = entry["path"]
        stack_dir = (repo_root / rel).resolve()
        shipped = phases_pkg.service_shipped(entry["service"])
        if shipped:
            compose_path = stack_dir / SHIPPED_COMPOSE
            if not compose_path.is_file():
                raise ValueError(
                    f"[S18] selected shipped stack {rel!r} has no {SHIPPED_COMPOSE}"
                )
            rendered_compose = compose_path.read_text(encoding="utf-8")
            scope_config = profile.config
        else:
            stack_cfg = config_model.render_stack(
                stack_dir,
                global_config=profile.config,
                preserve_state=True,
                ciu_context=ciu_context,
                write_rendered=False,
                environ=render_environ,
            )
            merged = config_model.deep_merge(profile.config, stack_cfg)
            scope_config = merged
            root_key = config_model.validate_stack_shape(stack_cfg)
            if render_environ is not None:
                engine.auto_generate_values(merged, repo_root=repo_root)
            else:
                engine.auto_generate_values(merged)
            _resolve_hostdirs_for_render(
                merged,
                stack_dir,
                repo_root,
                physical_root=Path(physical_root) if physical_root else None,
            )
            specs = secret_directives.discover(root_key, merged)
            compose_template = stack_dir / CIU_COMPOSE_TEMPLATE
            if not compose_template.is_file():
                raise ValueError(
                    f"[S18] selected stack {rel!r} has no {CIU_COMPOSE_TEMPLATE}; "
                    "declare it as a shipped stack to resolve its committed compose"
                )
            rendered_compose = composefile.render_compose(
                compose_template,
                composefile.guard_config(merged, specs),
                ciu_context=ciu_context,
                environ=environment,
            )

        try:
            import yaml
        except ImportError as exc:
            raise RuntimeError("[S18] PyYAML is required to resolve Compose identities") from exc
        try:
            compose_doc = yaml.safe_load(rendered_compose) or {}
        except yaml.YAMLError as exc:
            raise ValueError(f"[S18] rendered compose for {rel!r} is invalid: {exc}") from exc
        services = compose_doc.get("services", {}) if isinstance(compose_doc, dict) else {}
        if not isinstance(services, dict):
            raise ValueError(f"[S18] rendered compose for {rel!r} has no services table")
        for service_name, service_config in services.items():
            if not isinstance(service_config, dict):
                raise ValueError(
                    f"[S18] rendered service {rel}:{service_name} must be a table"
                )

        if require_closed_image_map:
            try:
                if image_isolation.compose_may_import_service_definitions(
                    rendered_compose
                ):
                    raise ValueError(
                        f"[CIU-117] primary stack {rel!r} imports Compose service "
                        "definitions; CIU cannot prove its complete image map"
                    )
            except image_isolation.ContainerOwnershipError as exc:
                raise ValueError(
                    f"[CIU-117] cannot read the primary image map for {rel!r}: {exc}"
                ) from exc
        scoped_compose = engine.scope_worktree_compose_images(
            repo_root, rendered_compose, **worktree_pkg.image_scope_kwargs(scope_config)
        )
        if scoped_compose != rendered_compose:
            rendered_compose = scoped_compose
            try:
                compose_doc = yaml.safe_load(rendered_compose) or {}
            except yaml.YAMLError as exc:
                raise ValueError(
                    f"[S18] scoped compose for {rel!r} is invalid: {exc}"
                ) from exc
            services = (
                compose_doc.get("services", {})
                if isinstance(compose_doc, dict) else {}
            )
            if not isinstance(services, dict):
                raise ValueError(
                    f"[S18] scoped compose for {rel!r} has no services table"
                )

        try:
            compose_project = engine.compose_project_name(profile.config, stack_dir)
        except ValueError:
            if image_map_only:
                compose_project = None
            else:
                compose_project = engine.identity_compose_project_name(
                    repo_root, stack_dir, allow_identity_repair=False
                )

        topology_services = profile.config.get("topology", {}).get("services", {})
        stack_identities: dict[str, dict] = {}
        for service_name, service_config in services.items():
            if not isinstance(service_config, dict):
                raise ValueError(
                    f"[S18] rendered service {rel}:{service_name} must be a table"
                )
            if service is not None and service_name != service:
                continue
            topology = (
                topology_services.get(service_name, {})
                if isinstance(topology_services, dict) else {}
            )
            row = {
                "container_name": service_config.get("container_name")
                or (
                    f"{compose_project}-{service_name}-1"
                    if compose_project is not None else None
                ),
                "hostname": service_config.get("hostname")
                or service_config.get("container_name")
                or (
                    f"{compose_project}-{service_name}-1"
                    if compose_project is not None else None
                ),
                "compose_key": service_name,
                "compose_project": compose_project,
                "network": network,
                "image": service_config.get("image"),
                "internal_host": topology.get("internal_host")
                if isinstance(topology, dict) else None,
                "port": topology.get("internal_port")
                if isinstance(topology, dict) else None,
            }
            if service_config.get("working_dir"):
                row["working_dir"] = service_config["working_dir"]
            if live:
                row["live"] = _resolve_identity_live_state(
                    compose_project, service_name
                )
            stack_identities[service_name] = row
        if stack_identities:
            identities[rel] = stack_identities

    if service is not None and not any(
        service in stack_services for stack_services in identities.values()
    ):
        scope = f" in stack {stack!r}" if stack is not None else ""
        raise ValueError(f"[S18] service {service!r} was not found{scope}")
    return {"schema_version": 1, "resolved": {"identities": identities}}


def _render_environment_for_checkout(repo_root: Path) -> dict[str, str]:
    """Use a checkout's generated facts instead of a sibling's shell values."""
    from .workspace_env import (
        LEGACY_IDENTITY_ENV_KEYS,
        MACHINE_FACT_ENV_KEYS,
        generated_facts_path,
        identity_env_from_facts,
        read_generated_facts,
        read_generated_machine_facts,
    )

    root = Path(repo_root).resolve()
    environment = dict(os.environ)
    for key in LEGACY_IDENTITY_ENV_KEYS:
        environment.pop(key, None)
    facts_path = generated_facts_path(root)
    if facts_path.is_file():
        facts = read_generated_facts(root, allow_repair=False)
        environment.update(identity_env_from_facts(facts))
        machine = read_generated_machine_facts(root)
        environment.update(
            {MACHINE_FACT_ENV_KEYS[key]: value for key, value in machine.items()}
        )
    return environment


def _require_primary_generated_facts(primary_root: Path) -> None:
    """CIU-176: refuse, naming the primary and the command, when it has no facts.

    The primary's template can only be rendered with the primary's OWN
    generated facts (shell exports are deliberately scrubbed). Without them
    the render stopped on "Missing required environment values in
    <primary>/ciu.global.defaults.toml.j2" although the worktree's shell was
    fully exported.
    """
    from .workspace_env import generated_facts_path

    if generated_facts_path(primary_root).is_file():
        return
    raise ValueError(
        f"[CIU-176] the primary checkout has no generated facts "
        f"({generated_facts_path(primary_root)}), so its image map cannot "
        "be compared with this worktree's build. This worktree's own "
        "template and facts are fine; run `ciu env generate` in the "
        f"primary CIU root (cd {shlex.quote(str(primary_root))} && "
        "ciu env generate), then retry."
    )


def resolve_primary_image_references(repo_root: Path) -> set[str]:
    """Resolve the primary checkout's active image map without writing files.

    CIU-117 compares a linked build against the primary CIU root's own
    configured selection. ``resolve_identities`` renders that checkout's
    Compose definitions and reads its generated identity by exact path; it
    does not inspect containers or mutate rendered files.
    """
    from . import image_isolation

    primary_root = worktree_pkg.primary_ciu_root(Path(repo_root).resolve())
    try:
        worktree_pkg.require_current_primary_facts(Path(repo_root).resolve())
    except worktree_pkg.WorktreeError as exc:
        raise ValueError(str(exc)) from exc
    _require_primary_generated_facts(primary_root)
    document = resolve_identities(
        primary_root,
        render_environ=_render_environment_for_checkout(primary_root),
        require_closed_image_map=True,
        image_map_only=True,
    )
    identities = document.get("resolved", {}).get("identities", {})
    if not isinstance(identities, dict):
        raise ValueError("[CIU-117] primary image map is not a service mapping")
    references: set[str] = set()
    for stack, services in identities.items():
        if not isinstance(services, dict):
            raise ValueError(
                f"[CIU-117] primary image map for stack {stack!r} is malformed"
            )
        for service, row in services.items():
            if not isinstance(row, dict):
                raise ValueError(
                    f"[CIU-117] primary image map for {stack}:{service} is malformed"
                )
            reference = row.get("image")
            if reference is None:
                continue
            if not isinstance(reference, str) or not reference.strip():
                raise ValueError(
                    f"[CIU-117] primary image map for {stack}:{service} has an "
                    "invalid image reference"
                )
            if "$" in reference:
                raise ValueError(
                    f"[CIU-117] primary image reference {reference!r} contains "
                    "unresolved Compose interpolation; CIU cannot prove the image map"
                )
            references.add(image_isolation.normalize_image_reference(reference))
    return references


def _resolve_identity_live_state(project: str, service: str) -> dict:
    """Read live Docker state by exact Compose labels for ``--live`` only."""
    try:
        result = procutil.docker(
            [
                "ps", "-a", "--filter", f"label=com.docker.compose.project={project}",
                "--filter", f"label=com.docker.compose.service={service}",
                "--format", "{{.ID}}",
            ],
            capture=True,
            check=False,
        )
    except (FileNotFoundError, OSError) as exc:
        raise RuntimeError(f"[S18] could not query Docker for {project}:{service}: {exc}") from exc
    if result.returncode != 0:
        raise RuntimeError(
            f"[S18] Docker query failed for {project}:{service}: "
            f"{(result.stderr or result.stdout or '').strip()}"
        )
    ids = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    if not ids:
        return {"state": "absent", "health": None, "containers": []}
    states: list[dict] = []
    for container_id in ids:
        inspected = procutil.docker(
            ["inspect", "--format", "{{json .State}}", container_id],
            capture=True,
            check=False,
        )
        if inspected.returncode != 0:
            raise RuntimeError(
                f"[S18] Docker inspect failed for {container_id}: "
                f"{(inspected.stderr or inspected.stdout or '').strip()}"
            )
        try:
            state = json.loads(inspected.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"[S18] Docker returned invalid state for {container_id}") from exc
        health = state.get("Health", {}).get("Status") if isinstance(state, dict) else None
        states.append({"container_id": container_id, "state": state, "health": health})
    return {
        "state": states[0]["state"].get("Status") if len(states) == 1 else "multiple",
        "health": states[0]["health"] if len(states) == 1 else None,
        "containers": states,
    }


def split_service_selector(selector: str) -> tuple[str, str | None]:
    """Parse the shared ``<stack>[:<service>]`` selector grammar."""
    if not isinstance(selector, str) or not selector:
        raise ValueError("[S18] service selector must be `<stack>[:<service>]`")
    if ":" not in selector:
        return selector, None
    stack, service = selector.rsplit(":", 1)
    if not stack or not service:
        raise ValueError("[S18] service selector must be `<stack>[:<service>]`")
    return stack, service


def select_service(
    identities: dict[str, dict[str, dict[str, Any]]], service: str | None,
) -> tuple[str, str, dict[str, Any]]:
    """Resolve one exact service from an already-filtered identity document."""
    stack_path = next(iter(identities), None)
    if stack_path is None:
        raise ValueError("[S18] selected stack has no rendered services")
    if len(identities) != 1:
        raise ValueError(
            "[S18] selector resolved more than one stack; select one stack explicitly"
        )
    stack_services = identities[stack_path]
    if service is None:
        if len(stack_services) != 1:
            raise ValueError(
                f"[S18] stack {stack_path!r} has {len(stack_services)} services; "
                "name one as `<stack>[:<service>]`"
            )
        service = next(iter(stack_services))
    identity = stack_services.get(service)
    if identity is None:
        raise ValueError(f"[S18] service {service!r} was not found in stack {stack_path!r}")
    return stack_path, service, identity


def exec_service(
    repo_root: Path,
    selector: str,
    argv: list[str],
    *,
    profiles: list[str] | None = None,
) -> int:
    """Run exact argv in one already-running service of this checkout."""
    from .workspace_env import read_generated_facts

    if not argv:
        raise ValueError("[S18] `ciu exec <stack>[:<service>] -- ARGV...` requires a command")
    stack, service = split_service_selector(selector)
    repo_root = Path(repo_root).resolve()
    document = resolve_identities(repo_root, stack=stack, profiles=profiles)
    identities = document["resolved"]["identities"]
    stack_path, service, identity = select_service(identities, service)

    global_config = load_global_config(repo_root, write_rendered=False)
    targets = worktree_pkg.resolve_exec_targets_config(global_config)
    matching_targets = [
        target for target in targets.values()
        if target.stack == stack_path and target.service == service
    ]
    if len(matching_targets) > 1:
        raise ValueError(
            f"[S18] multiple declared exec targets match {stack_path}:{service}: "
            + ", ".join(sorted(target.alias for target in matching_targets))
        )
    target = matching_targets[0] if matching_targets else None
    network = identity["network"]
    container_id = worktree_pkg._resolve_target_container(
        identity["compose_project"], service, network
    )
    if target is not None and target.requires_worktree_mount:
        facts = read_generated_facts(repo_root, allow_repair=False)
        physical_checkout = facts.get("physical_repo_root")
        if not physical_checkout:
            raise ValueError(
                f"[S18] {repo_root / INSTANCE_GENERATED_FACTS} has no physical_repo_root; "
                "cannot prove the declared worktree mount"
            )
        worktree_pkg._verify_checkout_mount(
            container_id, physical_checkout, target.workdir
        )

    workdir = target.workdir if target is not None else identity.get("working_dir")
    docker_argv = ["exec"]
    # Preserve ordinary pipe/script behavior, but make a directly invoked
    # shell usable from a terminal. Docker needs both flags together: `-i`
    # keeps stdin open and `-t` supplies the terminal the shell expects.
    if sys.stdin.isatty() and sys.stdout.isatty():
        docker_argv.append("-it")
    if workdir:
        docker_argv += ["-w", workdir]
    docker_argv += [container_id, *argv]
    result = procutil.docker(docker_argv, capture=False, check=False)
    return result.returncode


def stop_stack(
    repo_root: Path,
    selector: str,
    *,
    profiles: list[str] | None = None,
    phases: set[str] | None = None,
    protected_ack: bool = False,
) -> int:
    """Stop one selected stack's running containers and preserve its volumes.

    CIU-214: ``phases`` and ``protected_ack`` give ``--phases`` and
    ``--i-understand-this-is-protected`` the meaning they have on the main
    ``ciu down`` form: a stack outside the selected phases is refused (a
    narrowed teardown never widens), and an instance whose ``[deploy]`` table
    declares ``protected = true`` is refused (returns 1) without the
    acknowledgement. ``--yes`` needs no parameter: ``down`` never prompts.

    CIU-193: for a tagged config the stack's Compose project name is shared by
    every checkout with the same deploy tags, so only containers whose
    ownership labels prove they are this checkout's are stopped (the CIU-191
    rule); the others are named and left running. A checkout with no identity
    (``_clean_owner`` None) keeps the unfiltered behaviour.

    CIU-246 (R1): an EXPLICIT ``--dir`` is an explicit ONE-stack selection, so
    this form stops what ``up --dir`` started even when the active profile does
    not list that stack — the spelling that STARTED the stack can now STOP it.
    CIU-231(b) is the same defect seen from inside the stack: a relative ``--dir``
    resolves against the invocation's cwd (S1.1, at the CLI parse site), so
    ``down --dir .`` run in that stack names THAT stack instead of the root.
    The exemption lives in :func:`resolve_identities`'s ``explicit`` parameter
    rather than here: WHICH stacks a selection contains is
    ``_resolve_identity_stack_paths``'s job, and ``clean --dir`` and
    ``status --dir`` need the same one-entry selection without going through
    this function. R2 is untouched by it — WHAT is selectable widened; what may
    be REMOVED is still the CIU-193 ownership-filtered set below.
    """
    repo_root = Path(repo_root).resolve()
    relative_stack = _explicit_stack_relative(repo_root, selector)

    document = resolve_identities(
        repo_root, stack=relative_stack, profiles=profiles, phases=phases,
        explicit=True,
    )
    identities = document["resolved"]["identities"]
    rows = identities.get(relative_stack)
    if not isinstance(rows, dict) or not rows:
        raise ValueError(f"[S10] no resolved services for stack {relative_stack!r}")
    projects = {row.get("compose_project") for row in rows.values()}
    if None in projects or "" in projects or len(projects) != 1:
        raise ValueError(
            f"[S10] stack {relative_stack!r} does not resolve to one exact Compose project"
        )
    project = next(iter(projects))

    stop_profile = resolve_profiles(
        load_global_config(repo_root, write_rendered=False), profiles,
    )
    # CIU-214 / CIU-105: the same protected-instance gate as the main `down`.
    refusal = _refuse_if_protected(
        stop_profile.config,
        argparse.Namespace(i_understand_this_is_protected=protected_ack),
        "stop",
    )
    if refusal is not None:
        return refusal

    # CIU-193: a tagged Compose project is shared by every checkout with the
    # same deploy tags; stop only what this checkout's labels prove it owns.
    owner = None
    if _clean_owner(repo_root) is not None:
        owner = _stop_owner(repo_root, stop_profile.config)
    skipped: list[tuple[str, str]] = []
    listing = ["ps", "--filter", f"label=com.docker.compose.project={project}"]
    if owner is not None:
        try:
            containers = _owned_names(
                [*listing, "--format", _OWNER_LABEL_FORMAT], owner, skipped,
                what=f"docker ps while resolving Compose project {project!r}",
            )
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
    else:
        listed = procutil.docker(
            [*listing, "--format", "{{.ID}}"],
            capture=True,
            check=False,
        )
        if listed.returncode != 0:
            raise RuntimeError(
                f"docker ps failed while resolving Compose project {project!r}: {listed.stderr}"
            )
        containers = [line.strip() for line in (listed.stdout or "").splitlines() if line.strip()]
    _report_stop_skips(skipped)
    if not containers:
        info(f"No running containers for stack {relative_stack} (Compose project {project})")
        return 0

    stopped = procutil.docker(["stop", *containers], capture=True, check=False)
    if stopped.returncode != 0:
        raise RuntimeError(
            f"docker stop failed for stack {relative_stack} / Compose project {project}: "
            f"{stopped.stderr}"
        )
    success(f"stopped {len(containers)} container(s) for {relative_stack}")
    return 0


# ===========================================================================
# Vault preflight (S7.6) + misplaced-directive validation (S4.1/S4.5)
# ===========================================================================


def _is_vault_stack_path(config: dict, rel_path: str) -> bool:
    """Identify the vault stack by config key or a ``vault*`` directory name.

    vault.stack_path (default 'infra/vault') OR a stack directory whose final
    component starts with ``vault`` (e.g. ``infra/vault-core``).
    """
    configured = config.get("vault", {}).get("stack_path", "infra/vault")
    if rel_path == configured:
        return True
    return Path(rel_path).name.lower().startswith("vault")


def vault_preflight(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    rendered: dict[str, dict],
) -> None:
    """S7.6 vault ordering + S4.1/S4.5 misplaced-directive check.

    For each selected stack (using the already-rendered configs):
      - discover its secret specs (root key via validate_stack_shape) and
        check for misplaced directives (abort listing violations);
      - track whether ANY ``*_VAULT`` directive (ASK_VAULT / GEN_TO_VAULT)
        exists across the selection, and the earliest phase index of the
        vault stack.

    If vault-backed directives exist, the gate passes only when either the
    vault stack is in an EARLIER phase of the selection, or a Vault
    token+address resolve via S4.16.

    Raises
    ------
    ValueError
        Static validation failures (S10.3 → exit 2):
          - validate_stack_shape failure
          - misplaced-directive violation [S4.5/S4.1]
          - S7.6 no-token failure (configuration error: the stack TOML
            declares vault-backed secrets but the operator has not provided
            a token or placed the vault stack first)
    VaultError
        Runtime I/O failure resolving the Vault address (S10.3 → exit 1).
    """
    config = profile.config
    needs_vault = False
    needs_vault_at: Optional[float] = None
    vault_stack_at: Optional[float] = None

    for entry in selection:
        rel = entry["path"]
        # Shipped stacks (S8.6) have no CIU config/secrets — not rendered, not
        # vault-checked.
        if phases_pkg.service_shipped(entry["service"]):
            continue
        merged = config_model.deep_merge(config, rendered[rel])
        # validate_stack_shape raises ValueError on bad config (exit 2).
        root_key = config_model.validate_stack_shape(rendered[rel])

        misplaced = secret_directives.find_misplaced(merged, stack_root_key=root_key)
        if misplaced:
            paths = ", ".join(p for p, _ in misplaced)
            raise ValueError(
                f"[S4.5/S4.1] secret directive(s) or secrets table(s) outside "
                f"the '{root_key}.secrets' scope in stack '{rel}' at: {paths}"
            )

        specs = secret_directives.discover(root_key, merged)
        if any(s.kind in ("ASK_VAULT", "GEN_TO_VAULT") for s in specs):
            needs_vault = True
            if needs_vault_at is None or entry["phase_num"] < needs_vault_at:
                needs_vault_at = entry["phase_num"]

        if _is_vault_stack_path(config, rel):
            if vault_stack_at is None or entry["phase_num"] < vault_stack_at:
                vault_stack_at = entry["phase_num"]

    if not needs_vault:
        return

    # The vault stack runs strictly earlier in the selection → ordering satisfied.
    if vault_stack_at is not None and needs_vault_at is not None and vault_stack_at < needs_vault_at:
        info("[S7.6] vault stack precedes vault-backed stacks in the selection — OK")
        return

    # Otherwise a token + address must resolve now (S4.16).
    # VaultError from I/O issues propagates as-is (exit 1).
    token = resolve_vault_token(config, repo_root)
    addr = vault_addr_from_config(config)
    if not token:
        raise ValueError(
            "[S7.6] the selection declares *_VAULT secrets but the vault stack "
            "is not in an earlier phase and no Vault token resolved (VAULT_TOKEN "
            "env, vault.token_file, or the vault stack's hook-persisted "
            "'root_token' secret store file, S9.4a). "
            "Aborting before any phase runs."
        )
    info(f"[S7.6] Vault token + address ({addr}) resolved — OK")


def _producer_profile_stack_paths(config: dict, pdata: dict) -> set[str]:
    """Every stack path a profile deploys: its `stacks` list plus the services
    of its phases (S13.6 — producer presence is about DEPLOYED STACKS, not
    the profile label: an alias profile deploying the same stacks satisfies
    the producer just as well)."""
    paths: set[str] = set()
    stacks = pdata.get("stacks", [])
    if isinstance(stacks, list):
        for s in stacks:
            if isinstance(s, str) and s:
                paths.add(s)
    phases = pdata.get("phases", [])
    if isinstance(phases, list):
        phase_table = config.get("deploy", {}).get("phases", {})
        for pk in phases:
            if not isinstance(pk, str):
                continue
            phase = phase_table.get(pk, {})
            services = phase.get("services", []) if isinstance(phase, dict) else []
            for svc in services or []:
                if isinstance(svc, dict) and svc.get("path"):
                    paths.add(svc["path"])
    return paths


def producer_preflight(
    profile: profiles_pkg.Profile,
    selection: list[dict],
    rendered: dict[str, dict],
) -> None:
    """S13.4 / CIU-42 — refuse a partial selection that excludes a declared producer.

    A stack's ASK_VAULT directive may declare ``produced_by = "<profile>"``:
    the value at its Vault path is provisioned by THAT profile's deployment
    (e.g. an authentik hook writing its bootstrap token), not by this stack.
    When the invocation selects named profiles and a declared producer is not
    among them, the consuming stack can only fail later at materialization
    with the bare path name ([S4.2]) — so this preflight refuses UPFRONT,
    naming the producer profile, the path, and both remedies (deploy the
    producer profile, or seed the path out-of-band).

    Producer PRESENCE is judged by deployed stacks, not the profile label
    (adversarial review): the producer passes when any stack it deploys (its
    `stacks` list or its phases' services) is in the selection — so an alias
    profile deploying the same stacks satisfies it, and a `--phases` filter
    that narrowed the producer's stacks out still refuses.

    The default selection (no named profile = all phases) deploys every
    stack's provisioning, so there is nothing to refuse. An unknown producer
    profile name is a configuration error even under the default selection:
    a typo'd declaration must fail loudly, never silently protect nothing.
    ALL violations are reported together — one run names everything.
    """
    config = profile.config
    profiles_table = config.get("deploy", {}).get("profiles", {})
    selected_names = {
        n.strip() for n in (profile.name or "").split(",") if n.strip()
    }
    named_selection = bool(selected_names)
    selection_paths = {entry["path"] for entry in selection}

    refusals: list[str] = []
    for entry in selection:
        rel = entry["path"]
        if rel not in rendered:
            continue
        # Shipped stacks have no CIU secrets surface (S8.6).
        if phases_pkg.service_shipped(entry.get("service", {})):
            continue
        stack_cfg = rendered[rel]
        root_key = config_model.validate_stack_shape(stack_cfg)
        merged = config_model.deep_merge(config, stack_cfg)
        for spec in secret_directives.discover(root_key, merged):
            if spec.kind != "ASK_VAULT" or not spec.produced_by:
                continue
            producer = spec.produced_by
            pdata = profiles_table.get(producer)
            if not isinstance(pdata, dict):
                refusals.append(
                    f"  stack '{rel}': ASK_VAULT secret '{spec.name}' declares "
                    f"produced_by = {producer!r}, which is not a defined "
                    f"profile in [deploy.profiles]. Defined profiles: "
                    f"{', '.join(sorted(profiles_table)) or '(none)'}."
                )
                continue
            if named_selection and producer not in selected_names:
                producer_paths = _producer_profile_stack_paths(config, pdata)
                if producer_paths & selection_paths:
                    # A stack this producer deploys IS in the selection —
                    # the provisioning will run; the profile label differs.
                    continue
                refusals.append(
                    f"  stack '{rel}': ASK_VAULT secret '{spec.name}' reads "
                    f"Vault path '{spec.locator}', which is provisioned by "
                    f"profile '{producer}' — none of its stacks "
                    f"({', '.join(sorted(producer_paths)) or '(none)'}) are "
                    f"in your selection ({profile.name}). Deploy the producer "
                    f"profile or its stacks, or seed the path out-of-band "
                    "before deploying."
                )

    if refusals:
        raise ValueError(
            "[ERROR] Provisioning producers missing from the selection "
            "(S13.6):\n" + "\n".join(refusals)
        )


# ===========================================================================
# Provisioning preflight (requires/provides graph + live probe)
# ===========================================================================


def provisioning_graph(rendered: dict[str, dict]) -> dict[str, dict]:
    """``{stack_path: {"requires": [...], "provides": [...]}}`` for EVERY
    rendered stack (CIU-70).

    Distinct from the per-call ``stacks`` map :func:`provisioning_preflight`
    builds out of its ``selection``: a live probe resolves the container it
    execs into from the stack that ``provides`` the ref (S13.2), and when
    probing runs PER-PHASE that provider is, by construction, in an EARLIER
    phase — i.e. not in this call's ``selection``. Scoping the resolution graph
    to ``selection`` would report every cross-phase ref as "no stack provides
    it", so the graph handed to the probe is built from the full ``rendered``
    map instead.

    Why the WIDER graph is nonetheless SAFE — the property that makes this
    design sound, not merely convenient: ``rendered`` is not a repo-wide scan.
    It is itself selection-scoped and built per invocation
    (``render_selected_stacks(repo_root, profile, selection, ...)``), so it
    structurally cannot contain a stack this run did not select. Widening from
    ``selection`` to ``rendered`` therefore widens from "this phase" to "this
    run" and no further — a probe can never resolve its container from a stack
    outside the run's own profile/selection.

    A stack whose shape is invalid is SKIPPED rather than raising: it cannot
    contribute a provider anyway, the up-front ``lint=True`` pass has already
    failed the run over it (S13.3), and raising here would turn an unrelated
    stack's defect into a new per-phase failure mode.
    """
    graph: dict[str, dict] = {}
    for rel, stack_cfg in rendered.items():
        try:
            root_key = config_model.validate_stack_shape(stack_cfg)
        except ValueError:
            continue
        root_section = stack_cfg.get(root_key, {})
        requires = root_section.get("requires", [])
        provides = root_section.get("provides", [])
        if requires or provides:
            # CIU-89: threaded through so _resolve_probe_container can read a
            # per-ref override straight off this graph; absent -> {} (byte-
            # identical to before this key existed).
            graph[rel] = {
                "requires": requires,
                "provides": provides,
                "provides_container": root_section.get("provides_container", {}),
            }
    return graph


#: Seconds between polls of a retryable provisioning requirement (CIU-68).
#: Matches :func:`run_container_health_gate`'s own poll cadence, so the two
#: mechanisms that wait on the same convergence do not disagree about how
#: often to look.
_REQUIREMENT_POLL_INTERVAL_S = 5.0


def resolve_requirement_poll_budget_s(config: dict) -> float:
    """The bounded-poll budget for a retryable requirement (CIU-68(b)).

    ``[deploy.health].gate_timeout`` when the operator declared one (CIU-67's
    key: it is the same question — how long may a container legitimately take
    to converge), else :data:`DEFAULT_GATE_BUDGET_S`.

    Why this one does NOT derive per container the way S7.7's gate does: the
    gate reads each target's own rendered compose model, which it has in
    hand. This preflight probes a container belonging to a stack in an
    EARLIER phase, whose compose model this phase's render does not carry —
    so the per-container derivation genuinely is not available here, and
    `gate_timeout` is the operator's lever. Both fall back to the same
    Docker-derived default, so one number governs both waits.

    ``[deploy.health].timeout`` is deliberately not consulted: it is one
    probe attempt's duration (CIU-67).
    """
    declared = resolve_gate_timeout_s(config)
    return DEFAULT_GATE_BUDGET_S if declared is None else declared


#: A `stack:<selector>:healthy` / `:completed` requirement — the ONLY ref kind
#: whose truth depends on a container having converged across a phase
#: boundary, and therefore the one the S7.7 inter-phase gate exists to make
#: reliable (CIU-68).
_STACK_HEALTH_REF_RE = re.compile(r"^stack:.+:(healthy|completed)$")


def selection_stack_health_requirement(
    selection: list[dict], rendered: Optional[dict[str, dict]]
) -> Optional[str]:
    """The first `stack:*:healthy|completed` requirement in *selection*, or None.

    CIU-68(a). The S7.7 inter-phase health gate is the ONLY mechanism that
    makes such a requirement reliable across a phase boundary, yet it was not
    part of `ciu up`'s default action sequence: `health_after_phase` was
    ``"deploy" in actions and "healthcheck" in actions``, so a bare `ciu up`
    — the invocation this project's own docs prescribe — never gated, and
    neither flag appeared in `ciu up --help` for an operator to discover.

    Declaring one of these refs is therefore read as declaring the need for
    the gate: SELF-SELECTING, so a run with no such refs pays nothing. This
    is a derivation from what the selection already says, not a new default
    imposed on everybody.

    Shape errors are not this function's to report: a stack whose root table
    cannot be resolved is skipped here and refused moments later, loudly, by
    :func:`provisioning_preflight`'s own ``validate_stack_shape`` call on the
    same config.
    """
    if not rendered:
        return None
    for entry in selection:
        stack_cfg = rendered.get(entry.get("path", ""))
        if not isinstance(stack_cfg, dict):
            continue
        try:
            root_key = config_model.validate_stack_shape(stack_cfg)
        except ValueError:
            continue
        requires = (stack_cfg.get(root_key) or {}).get("requires") or []
        if not isinstance(requires, list):
            continue
        for ref in requires:
            if isinstance(ref, str) and _STACK_HEALTH_REF_RE.match(ref):
                return ref
    return None


def provisioning_preflight(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    rendered: dict[str, dict],
    *,
    no_preflight: bool = False,
    lint: bool = True,
    probe: bool = True,
) -> None:
    """Check requires/provides graph and probe live state for each stack's requires.

    Raises ValueError with a precise message on failure.
    Skipped when no_preflight=True (break-glass) or when no stack has requires/provides.

    ``lint`` runs the static graph check (needs the full selection — run ONCE
    up-front). ``probe`` runs the live state check; run it PER-PHASE by passing
    that phase's entries as ``selection`` (with ``lint=False``), so a stack's
    requires are probed only when its phase is about to deploy and the providers
    in earlier phases are already up. (A once-up-front live probe can never pass on
    a greenfield ``ciu up`` because the providers deploy later in the same run.)
    """
    if no_preflight:
        info("[INFO] --no-preflight: skipping provisioning preflight")
        return

    from . import provisioning as provisioning_pkg

    # Collect requires/provides from all rendered stacks
    stacks: dict[str, dict] = {}
    for entry in selection:
        rel = entry["path"]
        if rel not in rendered:
            continue
        stack_cfg = rendered[rel]
        # requires/provides live inside the root key table
        root_key = config_model.validate_stack_shape(stack_cfg)
        root_section = stack_cfg.get(root_key, {})
        requires = root_section.get("requires", [])
        provides = root_section.get("provides", [])
        if requires or provides:
            # Reject malformed typed refs early (spec §2 grammar). ValueError
            # propagates → exit 2 via engine._exit_code_for.
            config_model.validate_stack_provisioning(stack_cfg, source=rel)
            stacks[rel] = {
                "requires": requires,
                "provides": provides,
                "provides_container": root_section.get("provides_container", {}),
            }

    if not stacks:
        return  # no stack uses requires/provides — skip entirely

    # Graph lint (static; needs the full selection — run once up-front)
    if lint:
        lint_errors = provisioning_pkg.lint_graph(stacks)
        if lint_errors:
            raise ValueError(
                "[ERROR] Provisioning graph lint failed:\n"
                + "\n".join(f"  {e}" for e in lint_errors)
            )
        info("[INFO] Provisioning graph lint passed")

    # Live probing: probe each stack's requires (per-phase when called from the
    # deploy loop with that phase's entries as `selection`).
    if probe:
        config = profile.config
        # CIU-70: the graph a probe resolves its target container against must
        # span every rendered stack, not just this (possibly per-phase)
        # `selection` — see `provisioning_graph`.
        probe_graph = provisioning_graph(rendered)
        all_failed: list[str] = []
        # CIU-68(b): one bounded poll budget for the whole probe pass, taken
        # once so every retryable requirement in this phase shares one wall
        # clock rather than each getting a fresh full budget in sequence.
        budget_s = resolve_requirement_poll_budget_s(config)
        deadline = time.monotonic() + budget_s
        for entry in selection:
            rel = entry["path"]
            if rel not in stacks:
                continue
            requires = stacks[rel].get("requires", [])
            for ref in requires:
                # CIU-70 + CIU-68(b), merged deliberately: the `stacks=`
                # resolution graph and the bounded retry are orthogonal and
                # BOTH are required. Taking either side of this conflict
                # wholesale silently reverts the other — CIU-70's absence
                # fails every `pg:`/`minio:` ref closed with "no
                # requires/provides graph given"; CIU-68(b)'s absence brings
                # back the one-shot probe that failed a fresh `ciu up` on a
                # dependency reported `starting`. So the graph is threaded
                # through BOTH probe calls below, the initial one and the
                # in-loop re-probe.
                result = provisioning_pkg.probe_ref(
                    ref, config, repo_root, stacks=probe_graph
                )
                # A one-shot probe treated "reported `starting`, on track"
                # exactly like "will never satisfy" — the live failure mode
                # CIU-68 was filed for. Only a RETRYABLE non-satisfaction
                # polls; everything else still fails immediately.
                announced = False
                while (
                    not result.satisfied
                    and result.retryable
                    and time.monotonic() < deadline
                ):
                    if not announced:
                        info(
                            f"[S7.7] waiting up to {budget_s:g}s for '{ref}' "
                            f"(stack '{rel}'): {result.reason}"
                        )
                        announced = True
                    time.sleep(_REQUIREMENT_POLL_INTERVAL_S)
                    result = provisioning_pkg.probe_ref(
                        ref, config, repo_root, stacks=probe_graph
                    )
                if announced and result.satisfied:
                    info(f"[S7.7] '{ref}' satisfied while waiting")
                if not result.satisfied:
                    all_failed.append(f"  stack '{rel}' requires '{ref}': {result.reason}")

        if all_failed:
            raise ValueError(
                "[ERROR] Provisioning preflight failed — unsatisfied requirements:\n"
                + "\n".join(all_failed)
            )
        info("[INFO] Provisioning preflight passed")


# ===========================================================================
# Registry preflight (S7.9)
# ===========================================================================


def registry_preflight(config: dict) -> None:
    """S7.9 — when deploy.registry.url is set, require Docker credentials.

    Raises ValueError (S10.3 → exit 2) when credentials are missing for the
    configured registry URL: the operator must run ``docker login`` first —
    this is a configuration/setup failure, not a runtime I/O failure.
    """
    url = config.get("deploy", {}).get("registry", {}).get("url", "")
    if not url:
        return
    if registry_pkg.check_registry_auth(url):
        info(f"[S7.9] registry credentials present for {url} — OK")
        return
    raise ValueError(
        f"[S7.9] deploy.registry.url is '{url}' but no credentials were found "
        "in the Docker config (auths/credHelpers/credsStore). Run `docker "
        "login` for that registry, then retry."
    )


# ===========================================================================
# Image-revision preflight (S17, CIU-18) — fail CLOSED on stale artifacts
# ===========================================================================


@dataclass(frozen=True)
class ContainerProvenance:
    """One running container's provenance verdict (S17.3, CIU-20).

    ``status`` closed vocabulary (schema 2, CIU-39): ``match`` (baked
    revision equals the commit under test), ``mismatch`` (differs — including
    a DECLARED vendor image running at a different reference, i.e. vendor
    drift), ``unlabelled`` (no revision label and not declared), or
    ``vendor-pinned`` (the running image reference equals a declared
    ``[deploy.provenance] vendor_images`` entry).
    """

    name: str
    image: str
    labelled_revision: Optional[str]  # None (JSON null) when unknown, never ""
    status: str  # "match" | "mismatch" | "unlabelled" | "vendor-pinned"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "image": self.image,
            "labelled_revision": self.labelled_revision,
            "status": self.status,
        }


@dataclass(frozen=True)
class ProvenanceResult:
    """S17.3/CIU-20 — the machine-readable provenance verdict.

    Always built (never bare ``None``); :func:`verify_running_provenance` never
    raises. ``_provenance`` (cli.py) is the only place that turns this into
    prose/raise/warn behaviour. ``to_dict`` field order is the wire order.
    """

    schema_version: int
    instance: Optional[str]
    commit_under_test: Optional[str]
    tree_state: Optional[str]
    containers: Optional[list[ContainerProvenance]]
    overall: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "instance": self.instance,
            "commit_under_test": self.commit_under_test,
            "tree_state": self.tree_state,
            "containers": (
                None if self.containers is None
                else [c.to_dict() for c in self.containers]
            ),
            "overall": self.overall,
        }


def _image_reference_name(ref: str) -> str:
    """The CANONICAL NAME portion of an image reference (no tag, no digest).

    ``hashicorp/vault:1.15`` → ``hashicorp/vault``; ``vault@sha256:...`` →
    ``vault`` (canonicalized to ``docker.io/library/vault``); registry ports
    (``localhost:5000/img:tag``) are handled by splitting off the tag only
    when the colon sits in the LAST path segment. Canonicalization mirrors
    Docker's own defaults so declaration and running spellings agree even
    when written differently (adversarial review: ``docker.io/library/nginx``
    vs ``nginx``, uppercase registry hosts).
    """
    without_digest = ref.split("@", 1)[0]
    last = without_digest.rsplit("/", 1)[-1]
    if ":" in last:
        tag_len = len(last.rsplit(":", 1)[1])
        name = without_digest[: len(without_digest) - tag_len - 1]
    else:
        name = without_digest

    first, sep, rest = name.partition("/")
    if sep and ("." in first or ":" in first or first == "localhost"):
        # explicit registry host — case-insensitive by Docker's rules; the
        # implicit library/ namespace applies on Docker Hub alone
        if first.lower() == "docker.io" and "/" not in rest:
            return "docker.io/library/" + rest
        return f"{first.lower()}/{rest}"
    # no registry host → Docker Hub defaults
    if "/" not in name:
        return f"docker.io/library/{name}"
    return name


def _normalized_image_reference(ref: str) -> str:
    """Full-reference normalization for EXACT pin comparison: the name part
    canonicalizes as above; the tag/digest survive verbatim (tags are
    case-sensitive)."""
    without_digest, digest_sep, digest = ref.partition("@")
    last = without_digest.rsplit("/", 1)[-1]
    if ":" in last:
        tag_with_colon = without_digest[len(without_digest) - len(last.rsplit(":", 1)[1]) - 1:]
        name = without_digest[: -len(tag_with_colon)]
    else:
        name, tag_with_colon = without_digest, ""
    result = _image_reference_name(ref) + tag_with_colon
    if digest_sep:
        result += f"@{digest}"
    return result


def verify_running_provenance(
    project_prefix: str, *, vendor_images: Optional[list[str]] = None
) -> ProvenanceResult:
    """S17.2/S17.3 — build the machine-readable provenance verdict (CIU-20).

    **This is a TEST-time check, not a deploy-time one, and the distinction is
    the whole point.** At deploy time the question is "did I remember to bake?",
    which the operator discovers immediately. The question that produces bad
    EVIDENCE is asked later, against a stack that is already up: *does this
    passing integration run describe the code I think it does?* By then the
    containers are running, so the thing to inspect is the image each RUNNING
    container actually has — not what a compose file declares it would use.

    `bake` stamps ``org.opencontainers.image.revision`` (S17.1), which makes
    provenance *visible*; this makes it *binding*. Without it a live result is
    evidence about an unknown artifact — it reads as a fact about the code while
    being a fact about whichever image happened to be running. dstdns's own
    policy (AGENTS.md §4.1a) already classes that as a defect, with nothing
    enforcing it.

    Scoped to containers whose compose project starts with *project_prefix*
    (also recorded verbatim as ``instance``), so a sibling worktree instance
    (S16) — legitimately running a DIFFERENT commit — is never mistaken for
    this instance being stale.

    ALWAYS returns a :class:`ProvenanceResult` — never ``None``, and never
    raises. This function only builds the verdict; ``_provenance`` (cli.py) is
    the ONLY place that turns it into prose, a raise, or a warning, so the
    same verdict serves both the human CLI and ``--json`` machine consumers
    without ever mixing prose onto the JSON stream.

    *vendor_images* (CIU-39) is the consumer's declared vendor baseline: the
    exact image references expected to be third-party artifacts (e.g.
    ``hashicorp/vault:1.15``). A running container whose image EQUALS a
    declared entry is ``vendor-pinned`` — expected to be unlabelled, judged
    by reference equality, never by this repo's commit. A container whose
    image NAME matches a declared entry at any OTHER reference is vendor
    drift → ``mismatch`` (the declaration vouches for one artifact; a
    different one is running). Undeclared unlabelled images stay
    ``unlabelled``. This makes ``verified-match`` reachable for deployments
    whose containers are all pinned vendor artifacts (previously pinned at
    ``not-verified-no-evidence`` forever) — and it cannot mask a forgotten
    bake: an unlabelled image nobody declared stays ``unlabelled``, so only
    an operator falsely declaring their own image as vendor escapes, which is
    auditable config.

    ``overall`` is one of six closed values, decided in order: an unresolved
    identity is handled entirely by the CLI before this function is even
    called (``refused-no-identity`` never originates here); a non-checkout
    commit (``get_git_hash() == "dev"``) is ``not-verified-unknown``; a dirty
    tree is ``not-verified-dirty``; enumeration that could not run at all
    (no docker, or ``docker ps`` failed) is ``not-verified-no-evidence`` with
    ``containers: null``; a successful enumeration with at least one
    ``mismatch`` (commit drift OR vendor drift) is ``mismatch``; one with at
    least one ``match`` or ``vendor-pinned`` and no ``mismatch`` is
    ``verified-match`` — every checked container agrees with an expectation,
    the commit under test or a declared vendor reference; anything else
    (empty, or all undeclared-unlabelled) is ``not-verified-no-evidence``
    with the (possibly empty) container list.

    Documents are emitted at schema_version 2 (CIU-39 widened the closed
    vocabularies; strict consumers refuse unknown members, fail-closed).
    """
    commit = engine.get_git_hash()

    if commit == "dev":
        return ProvenanceResult(
            schema_version=2, instance=project_prefix, commit_under_test=commit,
            tree_state="not-a-checkout", containers=None,
            overall="not-verified-unknown",
        )

    if commit.endswith("-dirty"):
        return ProvenanceResult(
            schema_version=2, instance=project_prefix, commit_under_test=commit,
            tree_state="dirty", containers=None, overall="not-verified-dirty",
        )

    raw = _running_containers(project_prefix)
    if raw is None:
        return ProvenanceResult(
            schema_version=2, instance=project_prefix, commit_under_test=commit,
            tree_state="clean", containers=None,
            overall="not-verified-no-evidence",
        )

    declared = {_normalized_image_reference(v) for v in (vendor_images or [])}
    declared_by_name = {_image_reference_name(v) for v in declared}
    containers: list[ContainerProvenance] = []
    has_match = False
    has_mismatch = False
    has_vendor_pinned = False
    for name, image in raw:
        actual = _image_revision_label(image) or None
        # A DECLARED vendor image is judged by CANONICAL REFERENCE EQUALITY
        # ONLY (Docker's own normalization: registry-host case, the implicit
        # docker.io/library/ defaults): its OCI revision label belongs to the
        # upstream build, so comparing it against OUR commit would flag every
        # correctly-pinned vendor artifact as mismatch. The label (if any) is
        # still reported verbatim. Same image NAME at a different reference =
        # the declaration's artifact was swapped → drift, a mismatch.
        normalized_image = _normalized_image_reference(image)
        if normalized_image in declared:
            status = "vendor-pinned"
            has_vendor_pinned = True
        elif _image_reference_name(image) in declared_by_name:
            status = "mismatch"
            has_mismatch = True
        elif actual is None:
            status = "unlabelled"
        elif actual == commit:
            status = "match"
            has_match = True
        else:
            status = "mismatch"
            has_mismatch = True
        containers.append(ContainerProvenance(name, image, actual, status))
    containers.sort(key=lambda c: c.name)

    if has_mismatch:
        overall = "mismatch"
    elif has_match or has_vendor_pinned:
        overall = "verified-match"
    else:
        overall = "not-verified-no-evidence"

    return ProvenanceResult(
        schema_version=2, instance=project_prefix, commit_under_test=commit,
        tree_state="clean", containers=containers, overall=overall,
    )


def _running_containers(project_prefix: str) -> Optional[list[tuple[str, str]]]:
    """``(name, image)`` for running containers in this instance's projects.

    Filtered by the compose PROJECT label, which carries the instance id — a
    sibling worktree instance (S16) legitimately runs a different commit and
    must never be reported as this instance being stale. Docker's label filter
    is exact-match only, so the prefix test is applied here.

    Returns ``None`` when enumeration could not run at all (no docker CLI, or
    ``docker ps`` failed) — distinct from ``[]``, a successful enumeration that
    found nothing. Collapsing both to ``[]`` (CIU-20's own defect) let a
    docker-less host emit ``verified-match`` with ``containers: []``: a green
    provenance document attesting nothing.
    """
    try:
        res = procutil.docker(
            ["ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Label \"com.docker.compose.project\"}}"],
            capture=True, check=False,
        )
    except (FileNotFoundError, OSError):
        return None
    if res.returncode != 0:
        return None
    out: list[tuple[str, str]] = []
    for line in (res.stdout or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        name, image, project = (p.strip() for p in parts)
        if project.startswith(project_prefix):
            out.append((name, image))
    return out


def _image_revision_label(image: str) -> str:
    """The image's ``org.opencontainers.image.revision``, or "" when unknown.

    Returns "" for an absent image too: a missing image is compose's problem to
    report, and inventing a mismatch verdict for it would be a wrong answer
    dressed as a safety check.
    """
    try:
        res = procutil.docker(
            ["image", "inspect", image, "--format",
             '{{index .Config.Labels "org.opencontainers.image.revision"}}'],
            capture=True, check=False,
        )
    except (FileNotFoundError, OSError):
        return ""
    if res.returncode != 0:
        return ""
    value = (res.stdout or "").strip()
    return "" if value in ("", "<no value>") else value


# ===========================================================================
# Governance slice preflight (D-G9 checks 1 & 3, S15.8/S15.16) — fail CLOSED
# ===========================================================================


def _resolve_entry_governance(
    entry: dict,
    rendered: dict[str, dict],
    config: dict,
) -> Optional[tuple[dict, str]]:
    """Re-resolve ONE selection entry's effective governance table and the
    slice it would place containers under.

    Shared by :func:`governance_slice_preflight` (which needs it for every
    entry up front) and the two per-entry S15.23 functions below (which need
    it again at deploy time, one entry at a time) — the resolution chain is
    identical and non-obvious enough that two copies would drift.

    Returns ``(gov_cfg, slice_name)``, or ``None`` when this entry has nothing
    to govern: a shipped stack (S8.6 — no CIU config at all), a stack that was
    not rendered, a stack whose rendered shape does not validate, one with no
    ``[<root>.governance]`` table, one with governance disabled, or one whose
    resolved ``cgroup_parent`` is not a ``.slice`` name (S15.8 places under a
    slice; anything else is not a governed slice placement).

    Propagates ``ValueError`` from
    :func:`governance.resolve_cgroup_parent` — a stack that neither names a
    slice nor picks up the ambient env var is exactly the "misconfigured, must
    not deploy" case the preflight exists to catch, so it is never swallowed
    here.
    """
    rel = entry["path"]
    if phases_pkg.service_shipped(entry["service"]):
        return None
    if rel not in rendered:
        return None
    try:
        root_key = config_model.validate_stack_shape(rendered[rel])
    except ValueError:
        return None
    merged = config_model.deep_merge(config, rendered[rel])
    raw_governance = governance_mod.resolve_stack_governance(
        merged.get(root_key, {}).get("governance"), config
    )
    if raw_governance is None:
        return None
    gov_cfg = governance_mod.resolve_config(raw_governance)
    if not gov_cfg.get("enabled"):
        return None
    slice_name = governance_mod.resolve_cgroup_parent(str(gov_cfg.get("cgroup_parent") or ""))
    if not slice_name.endswith(".slice"):
        return None
    return gov_cfg, slice_name


def _entry_prior_instance_scopes(
    repo_root: Path, entry: dict, gov_cfg: dict,
) -> tuple[list[str], str]:
    """Transient scope units of *entry*'s OWN currently-running instance (CIU-96).

    S15.23 admission runs BEFORE ``_run_stack``, so a redeploy's outgoing
    containers are still up and still counted as occupants of the guaranteed
    slice. Without correlating them back to this entry, the sum carries the
    outgoing claim AND the incoming candidate at once and spuriously refuses a
    redeploy whose net claim never changes.

    The correlation reuses what is already on disk and already proven: the
    ``ciu.compose.yml`` rendered by this entry's PREVIOUS deploy. Nothing in
    ``action_deploy`` removes or rewrites it before the admission check — the
    render happens inside ``_run_stack``, after — so on a redeploy it is the
    previous invocation's own file, naming the previous invocation's own
    containers. From each non-exempt service's ``container_name`` this walks
    the identical chain :func:`apply_mem_min_injections` already walks in the
    other direction (``docker inspect .State.Pid`` →
    :func:`governance.container_transient_scope`), landing on the same
    ``docker-<id>.scope`` unit names :func:`governance.enumerate_slice_children`
    reports as the slice's child cgroups.

    **Why not a label filter.** A live ``docker ps --filter label=...`` would
    survive a stale compose file, but CIU injects no identifying label onto
    governed containers today — ``governance.build_injections`` emits only
    ``cgroup_parent`` plus explicitly configured
    ``mem_limit``/``memswap_limit``/``mem_reservation``/
    ``cpus``/``blkio_config`` (plus the KSM ``environment``/``volumes``
    opt-in — still nothing label-shaped) — so that route means inventing a
    whole labeling scheme, a strictly larger change than the defect
    warrants.

    **Fails closed by construction.** Every failure mode — no prior compose
    file (a genuine FIRST deploy), unreadable or malformed YAML, a stale
    compose naming containers that no longer exist, a container that is not
    running, a name Docker cannot resolve — yields no scope for that service,
    so nothing is excluded and admission behaves exactly as it did before this
    fix. **The dangerous direction (excluding an occupant that is NOT this
    entry's) is NOT unreachable in principle** — Docker's name uniqueness
    only guarantees at most one container holds a name at a given instant, it
    does not guarantee the container currently holding a name read out of a
    possibly-stale prior compose file is still THIS entry's. Over-exclusion
    needs two things to hold at once: a stale prior compose whose
    ``container_name`` has since been claimed by a DIFFERENT entry (a
    renamed stack, a changed ``project_name``, a copy-pasted stack), AND that
    entry's container living in the SAME guaranteed slice (exclusion is by
    intersection against ``enumerate_slice_children``, so a container in any
    other slice can never be dropped regardless). CIU's
    ``{project}-{env}-{service}`` naming convention makes the collision
    unlikely in practice, but does not rule it out — this is a known,
    low-probability residual risk, not a proven-impossible one.

    Exempt services are skipped, mirroring
    :func:`apply_mem_min_injections`' own filter: CIU never applied a floor to
    them, so it must not credit itself with removing one.

    Returns ``(scope_units, note)``. Never raises, and never warns: a missing
    prior instance is the overwhelmingly common case (every first deploy), not
    a condition worth reporting.
    """
    import yaml

    from .config_constants import CIU_COMPOSE_OUTPUT

    compose_path = (repo_root / entry["path"]).resolve() / CIU_COMPOSE_OUTPUT
    try:
        compose = yaml.safe_load(compose_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return [], (
            f"no readable prior {CIU_COMPOSE_OUTPUT} for {entry['path']} — "
            "treating this as a first deploy with no outgoing instance"
        )
    services = compose.get("services") if isinstance(compose, dict) else None
    if not isinstance(services, dict) or not services:
        return [], (
            f"the prior {CIU_COMPOSE_OUTPUT} for {entry['path']} declares no "
            "services — no outgoing instance to exclude"
        )

    exempt = set(gov_cfg.get("exempt_services") or [])
    scopes: list[str] = []
    for compose_service, definition in services.items():
        if compose_service in exempt or not isinstance(definition, dict):
            continue
        cname = definition.get("container_name")
        if not isinstance(cname, str) or not cname.strip():
            continue
        state = _inspect_state(cname.strip())
        pid = int(state.get("Pid") or 0) if isinstance(state, dict) else 0
        scope, _note = governance_mod.container_transient_scope(pid)
        if scope is not None:
            scopes.append(scope)
    if not scopes:
        return [], (
            f"{entry['path']} has no currently-running prior instance to "
            "exclude from the admission sum"
        )
    return scopes, (
        f"{entry['path']}'s outgoing instance occupies "
        f"{', '.join(scopes)} — excluded from the admission sum (CIU-96)"
    )


def mem_min_admission_check(
    repo_root: Path,
    entry: dict,
    rendered: dict[str, dict],
    config: dict,
) -> None:
    """S15.23 (CIU-94b) — admission control for ONE stack about to start.

    Unlike :func:`governance_slice_preflight` (a one-time, up-front check of
    slice EXISTENCE and DECLARED-floor adequacy — an unrelated question, and
    deliberately not merged with this one), this is a LIVE, per-entry check
    run immediately before the stack starts, so it reflects state as earlier
    entries in *this same run* come up. Sum the guaranteed slice's current
    occupants' own live ``memory.min`` values, add this stack's declared
    claim, and refuse if the total would exceed the slice's own
    host-provisioned ceiling (`CGROUP-NOTES.md`'s "static ceiling + admission
    control" design).

    **Granularity — one claim per STACK, not per compose service.** The
    candidate is this stack's single declared ``mem_min``, matching
    :func:`governance_slice_preflight`'s own existing aggregation. This is
    forced by architecture: at this call site the compose YAML has not been
    rendered to disk yet, and host-state probing deliberately lives in
    ``deploy.py`` rather than the render pipeline. A multi-service stack
    therefore under-counts here relative to what
    :func:`apply_mem_min_injections` actually applies (the same declared value
    on EVERY non-exempt service), which dilutes the kernel's proportional
    protection for every OTHER occupant of the slice, not just this stack.
    That degrades gracefully — the same proportional-overcommit tolerance
    `CGROUP-NOTES.md` already accepts for the concurrent-admission race — and
    is documented as a known v1 limitation in SPEC.md S15.23.

    **Redeploys (CIU-96, ciu-P51).** This runs before ``_run_stack`` stops the
    entry's own previous container, so that outgoing instance is still a live
    occupant of the slice. :func:`_entry_prior_instance_scopes` resolves its
    transient scope units from the PRIOR deploy's own rendered compose file
    and they are excluded from the sum, so a no-net-change redeploy of a stack
    that already fills its ceiling admits. Only that entry's own outgoing
    scopes are excluded — an unrelated occupant, or a second concurrent
    instance of the same stack, still counts and can still be refused.

    Silently a no-op when governance is off, no ``mem_min`` is declared, or
    ``cgroup_parent`` does not resolve to a slice.

    Raises
    ------
    ValueError
        ``[S15.23]`` when admitting this stack would exceed the slice's live
        ceiling, via ``warn_policy.warn_or_raise(severity="ERROR")`` — under
        the default ``ciu.exit_on = "ERROR"`` that raises (S10.3 → exit 2).
        Also ``[S15.16]`` for a malformed ``mem_min`` size string, unchanged.
    """
    resolved = _resolve_entry_governance(entry, rendered, config)
    if resolved is None:
        return
    gov_cfg, slice_name = resolved
    mem_min_raw = str(gov_cfg.get("mem_min") or "")
    if not mem_min_raw:
        return
    try:
        candidate = governance_mod.parse_size_to_bytes(mem_min_raw)
    except ValueError as exc:
        raise ValueError(
            f"[S15.16] {entry['path']}: [<root>.governance].mem_min={mem_min_raw!r} "
            f"is not a valid size: {exc}"
        ) from exc

    # CIU-96 — the entry's OWN outgoing instance is still running at this
    # point (`_run_stack` stops it below), so it would otherwise be counted
    # alongside the candidate that is about to replace it. Exclude exactly
    # those scopes, nothing else: a different stack, or a second concurrent
    # instance of this one, stays in the sum and can still be refused.
    exclude_scopes, exclude_note = _entry_prior_instance_scopes(
        repo_root, entry, gov_cfg
    )
    admit, note = governance_mod.check_mem_min_admission(
        slice_name, candidate, exclude_scopes=exclude_scopes
    )
    if exclude_scopes:
        info(f"[INFO] [S15.23] {exclude_note}")
    if admit is None:
        info(f"[INFO] [S15.23] {note}")
        return
    if admit:
        info(f"[INFO] [S15.23] mem_min admission OK — {note}")
        return
    warn_policy.warn_or_raise(
        f"[S15.23] {entry['path']}: admitting this stack's declared mem_min "
        f"({mem_min_raw}) would push the live sum of guaranteed claims under "
        f"'{slice_name}' past that slice's own provisioned MemoryMin ceiling. "
        "The ceiling is a deliberate, human-set total (host-setup's "
        "DEV_MEMORY_MIN_GUARANTEED_CEILING) for everything guaranteed there "
        "combined — starting anyway would not grant this container its floor, "
        "it would shrink every current occupant's. Stop an occupant, lower "
        "this stack's mem_min, or raise the slice's ceiling host-side. "
        f"{note}",
        severity="ERROR", config=config,
    )


def apply_mem_min_injections(
    repo_root: Path,
    entry: dict,
    rendered: dict[str, dict],
    config: dict,
) -> None:
    """S15.23 (CIU-94a) — apply a declared ``mem_min`` to each of this stack's
    now-running containers, on the container's OWN transient scope.

    Runs immediately after a successful ``_run_stack``: by that point the
    containers are genuinely running AND the compose file has been rendered to
    disk, so this can enumerate the stack's ACTUAL services and their concrete
    ``container_name``s (the same ``yaml.safe_load`` →
    ``services[...]["container_name"]`` pattern
    :func:`resolve_selection_health_containers` already uses) rather than
    guessing a name. For each non-exempt service:
    ``docker inspect .State.Pid`` → :func:`governance.container_transient_scope`
    → :func:`governance.set_scope_memory_min`.

    The same declared value goes onto EVERY non-exempt service, matching
    ``governance.build_injections``' existing precedent for
    ``mem_limit``/``mem_reservation`` (see S15.23 for the admission-time
    consequence of that).

    **This is CIU's only host write** — see docs/DESIGN-NOTES.md D9. It is
    gated inside :func:`governance.set_scope_memory_min` by the identical
    ``_systemd_is_pid1()`` check every S15.16/S15.22 probe uses (a silent
    no-op in CIU's own devcontainer), and it only ever touches the ONE
    transient scope Docker just created for a container THIS deploy started —
    never a shared slice, no privilege escalation, no daemon, no helper
    container.

    Reports every failure at ``[WARN]`` (``[S15.23]``), deliberately the
    opposite of :func:`mem_min_admission_check`'s ERROR: the deploy has
    already succeeded by this point, and "the declared floor did not apply" is
    the same "declared intent unfulfilled" severity class S15.16 already
    treats as a warning, not a new deploy-blocking condition.

    Raises
    ------
    ValueError
        Only for a malformed ``mem_min`` size string (``[S15.16]``,
        :func:`governance.parse_size_to_bytes`, unchanged and never softened).
        Under ``--no-preflight`` both the preflight and the admission check
        are skipped, so this is the FIRST parse attempt — the raise then lands
        here, after ``_run_stack``, with the container already running. That
        is deliberate: a typo in the stack's own config is a shape error, and
        swallowing it just because a container already started would leave the
        typo silently unreported.
    """
    import yaml

    from .config_constants import CIU_COMPOSE_OUTPUT

    resolved = _resolve_entry_governance(entry, rendered, config)
    if resolved is None:
        return
    gov_cfg, slice_name = resolved
    mem_min_raw = str(gov_cfg.get("mem_min") or "")
    if not mem_min_raw:
        return
    try:
        required = governance_mod.parse_size_to_bytes(mem_min_raw)
    except ValueError as exc:
        raise ValueError(
            f"[S15.16] {entry['path']}: [<root>.governance].mem_min={mem_min_raw!r} "
            f"is not a valid size: {exc}"
        ) from exc

    rel = entry["path"]
    compose_path = (repo_root / rel).resolve() / CIU_COMPOSE_OUTPUT
    try:
        compose = yaml.safe_load(compose_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        warn_policy.warn_or_raise(
            f"[S15.23] {rel}: declared mem_min={mem_min_raw} could not be applied — "
            f"the rendered {CIU_COMPOSE_OUTPUT} is unreadable ({exc}), so this "
            "stack's containers cannot be enumerated",
            severity="WARN", config=config,
        )
        return
    services = compose.get("services") if isinstance(compose, dict) else None
    if not isinstance(services, dict) or not services:
        warn_policy.warn_or_raise(
            f"[S15.23] {rel}: declared mem_min={mem_min_raw} could not be applied — "
            f"the rendered {CIU_COMPOSE_OUTPUT} declares no services",
            severity="WARN", config=config,
        )
        return

    exempt = set(gov_cfg.get("exempt_services") or [])
    for compose_service, definition in services.items():
        if compose_service in exempt or not isinstance(definition, dict):
            continue
        cname = definition.get("container_name")
        if not isinstance(cname, str) or not cname.strip():
            warn_policy.warn_or_raise(
                f"[S15.23] {rel}: service '{compose_service}' has no concrete "
                f"container_name, so its declared mem_min={mem_min_raw} could "
                "not be applied to a scope",
                severity="WARN", config=config,
            )
            continue
        cname = cname.strip()
        state = _inspect_state(cname)
        pid = int(state.get("Pid") or 0) if isinstance(state, dict) else 0
        scope, scope_note = governance_mod.container_transient_scope(pid)
        if scope is None:
            warn_policy.warn_or_raise(
                f"[S15.23] {rel}: could not resolve a transient scope for "
                f"container '{cname}', so its declared mem_min={mem_min_raw} "
                f"was not applied — {scope_note}",
                severity="WARN", config=config,
            )
            continue
        applied, note = governance_mod.set_scope_memory_min(scope, required)
        if applied:
            info(
                f"[INFO] [S15.23] mem_min applied — {rel}/{compose_service} "
                f"({cname}) under {slice_name}: {note}"
            )
        else:
            warn_policy.warn_or_raise(
                f"[S15.23] {rel}: declared mem_min={mem_min_raw} was NOT applied "
                f"to container '{cname}' — the container is running WITHOUT the "
                f"floor its stack declared. {note}",
                severity="WARN", config=config,
            )


_COMPOSE_CGROUP_PARENT_RE = re.compile(
    r"""^\s*cgroup_parent:\s*["']?([A-Za-z0-9_.@:\\-]+\.slice)["']?\s*(?:#.*)?$""",
    re.MULTILINE,
)
#: Slices every systemd host already has; naming one is not a governance claim.
_DEFAULT_SLICES = frozenset({"-.slice", "system.slice", "user.slice", "machine.slice"})


def _compose_authored_slices(repo_root: Path, entry: dict) -> list[str]:
    """CIU-150: literal named slices a stack's compose file authors itself.

    Scans the committed compose text (``ciu.compose.yml.j2`` or the shipped
    ``docker-compose.yml``) for a literal ``cgroup_parent: <name>.slice``.
    Templated values (``{{ ... }}``) do not match and are left to the
    governance table path. Default systemd slices are ignored.
    """
    from .config_constants import CIU_COMPOSE_TEMPLATE, SHIPPED_COMPOSE

    stack_dir = repo_root / entry["path"]
    names = (SHIPPED_COMPOSE,) if phases_pkg.service_shipped(entry["service"]) else (CIU_COMPOSE_TEMPLATE,)
    found: list[str] = []
    for name in names:
        path = stack_dir / name
        if not path.is_file():
            continue
        for match in _COMPOSE_CGROUP_PARENT_RE.finditer(path.read_text(encoding="utf-8")):
            slice_name = match.group(1)
            if slice_name not in _DEFAULT_SLICES and slice_name not in found:
                found.append(slice_name)
    return found


def governance_slice_preflight(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    rendered: dict[str, dict],
    *,
    no_preflight: bool = False,
) -> None:
    """D-G9 checks 1 & 3 — verify every explicitly-configured governance slice
    exists (S15.8) and, where a stack declares ``mem_min`` (S15.16), that the
    slice's live ``MemoryMin=`` actually meets it.

    Background (S15.8): S15 governance can inject
    ``cgroup_parent = "<name>.slice"`` into every non-exempt service. With
    the systemd cgroup driver, a slice with no static unit file is
    implicitly, transiently created by systemd on first reference — with NO
    resource limits of its own. The compose file then "looks" governed
    (``cgroup_parent`` is set) but the container runs completely unconfined
    at the slice level, silently. This preflight catches that BEFORE any
    phase starts, by asking the host's systemd whether the named slice is
    actually loaded (:func:`governance.check_slice_unit`).

    Checks every enabled stack's RESOLVED slice (:func:`governance.resolve_cgroup_parent`
    — explicit config, else the ambient ``CGROUP_PARENT_DEV_BACKGROUND``, else
    that call itself raises) — there is no more "CIU's own shipped default"
    to skip (host dev-tier cgroup governance rollout,
    nyxloom/docs/plan-resource-governance.md): governance.GOVERNANCE_DEFAULTS
    no longer hardcodes a slice name, so every resolved slice gets the same
    existence check, including whatever the ambient default resolves to —
    that used to be silently exempted here, which meant the MOST common case
    (a stack relying on the shipped default rather than naming its own slice)
    was also the one case this preflight never actually checked.

    Skipped entirely when *no_preflight* is set (the same break-glass flag
    :func:`provisioning_preflight` honors), or when the host has no
    ``systemctl`` at all — a non-systemd host cannot honor governance slices
    either way, so that is an informational note, not a CIU error.

    Raises
    ------
    ValueError
        [S15.G9-1] a systemd host is missing a named, non-default governance
        slice (S10.3 → exit 2 — a configuration/setup failure, mirroring
        :func:`registry_preflight`'s missing-`docker login` pattern), or
        [S15.16] a stack declares ``mem_min`` and the resolved slice's live
        ``MemoryMin=`` does not meet it.
    """
    if no_preflight:
        info("[INFO] --no-preflight: skipping governance slice preflight")
        return

    config = profile.config
    # slice_name -> [stack rel paths that would place a container under it]
    checked: dict[str, list[str]] = {}
    # slice_name -> max declared mem_min in bytes across stacks sharing it
    mem_min_required: dict[str, int] = {}
    mem_min_sources: dict[str, list[str]] = {}
    compose_authored: set[str] = set()

    for entry in selection:
        rel = entry["path"]
        # Shipped stacks (S8.6, no CIU config), unrendered/invalid stacks, and
        # stacks with no enabled governance table resolve to None here. This
        # may raise ValueError (no hardcoded fallback) if a stack neither
        # names a slice explicitly nor picks up the ambient env var — that is
        # exactly the "misconfigured, must not deploy" case this preflight
        # exists to catch, so let it propagate.
        # CIU-150: a compose-authored cgroup_parent places containers outside
        # the governance table; it needs the same loaded-slice proof.
        for authored in _compose_authored_slices(repo_root, entry):
            checked.setdefault(authored, []).append(rel)
            compose_authored.add(authored)
        resolved = _resolve_entry_governance(entry, rendered, config)
        if resolved is None:
            continue
        gov_cfg, slice_name = resolved
        checked.setdefault(slice_name, []).append(rel)

        mem_min_raw = str(gov_cfg.get("mem_min") or "")
        if mem_min_raw:
            try:
                required = governance_mod.parse_size_to_bytes(mem_min_raw)
            except ValueError as exc:
                raise ValueError(
                    f"[S15.16] {rel}: [<root>.governance].mem_min={mem_min_raw!r} "
                    f"is not a valid size: {exc}"
                ) from exc
            mem_min_required[slice_name] = max(mem_min_required.get(slice_name, 0), required)
            mem_min_sources.setdefault(slice_name, []).append(rel)

    if not checked:
        return

    missing: list[str] = []
    missing_slice_names: set[str] = set()
    for slice_name, stacks in checked.items():
        exists, note = governance_mod.check_slice_unit(slice_name)
        if exists is None:
            if compose_authored:
                # CIU-150: an unprovable host (cockpit, no systemd PID 1) is
                # not a refusal, but a compose-authored slice goes unchecked,
                # so say so loudly instead of an INFO line.
                warn_policy.warn_or_raise(
                    "[S15.G9-1] cannot prove compose-authored cgroup_parent "
                    f"slice(s) {sorted(compose_authored)} are loaded on the "
                    f"Docker host — an absent slice is auto-created "
                    f"UNBOUNDED: {note}",
                    severity="WARN", config=config,
                )
            else:
                info(f"[INFO] [S15.G9-1] {note}")
            return  # inconclusive/no-systemd applies to every slice equally
        if exists:
            info(f"[INFO] [S15.G9-1] governance slice OK — {note}")
        else:
            missing.append(f"  '{slice_name}' (used by: {', '.join(stacks)}) — {note}")
            missing_slice_names.add(slice_name)

    # S15.22 (CIU-95) — the host-wide mount flag every declared mem_min
    # depends on. Evaluated ONCE, and only when some stack actually declares
    # a floor for it to matter to: it is a property of /proc/mounts, not of
    # any slice, so folding it into the per-ancestor walk below would re-run
    # an identical, slice-independent check once per ancestor per slice for
    # zero additional information.
    if mem_min_required:
        recursiveprot, rp_note = governance_mod.check_memory_recursiveprot()
        if recursiveprot is None:
            info(f"[INFO] [S15.22] {rp_note}")
        elif recursiveprot:
            info(f"[INFO] [S15.22] memory_recursiveprot OK — {rp_note}")
        else:
            # ERROR, not WARN — deliberately stronger than the [S15.16]
            # ancestor-chain finding immediately below, and the difference is
            # blast radius, not confidence. An inadequate ancestor chain
            # scopes to ONE slice's declared value; other slices' floors on
            # the same host are unaffected. A missing memory_recursiveprot
            # invalidates EVERY declared mem_min on the ENTIRE host at once,
            # silently, no matter how adequate any individual chain reports.
            # This matches mdt-host-check.sh's own FAIL-not-WARN treatment of
            # the identical flag.
            warn_policy.warn_or_raise(
                "[S15.22] cgroup2 is mounted WITHOUT memory_recursiveprot — every "
                "declared mem_min on this host is currently a NO-OP even where "
                "MemoryMin= is correctly set and the ancestor chain is otherwise "
                "adequate (CGROUP-NOTES.md §5: a slice's protection never reaches "
                "the container pages below it, while `systemctl show` keeps "
                "reporting the value you set). Remount /sys/fs/cgroup with "
                "memory_recursiveprot (it is normally systemd's own default — a "
                "runtime remount elsewhere is the usual cause of it going "
                "missing), or remove the mem_min declarations that depend on it. "
                f"{rp_note}",
                severity="ERROR", config=config,
            )

    # S15.16 (D-G9 check 3) — only meaningful for slices that DO exist; a
    # missing slice is already reported (and about to abort) above.
    inadequate: list[str] = []
    for slice_name, required in mem_min_required.items():
        if slice_name in missing_slice_names:
            continue
        adequate, note = governance_mod.check_memory_min_ancestor_chain(slice_name, required)
        if adequate is None:
            info(f"[INFO] [S15.16] {note}")
        elif adequate:
            info(f"[INFO] [S15.16] mem_min OK — {note}")
        else:
            sources = ", ".join(mem_min_sources[slice_name])
            inadequate.append(f"  '{slice_name}' (declared by: {sources}, requires >= {required} bytes) — {note}")

    if missing:
        raise ValueError(
            "[S15.G9-1] governance names a cgroup slice that is not installed "
            "on this host. Docker/systemd will auto-create a missing slice "
            "TRANSIENTLY with NO resource limits (S15.8) — the container will "
            "appear governed (cgroup_parent is set) but run completely "
            "unbounded. Install the slice unit(s) first (a systemd .slice "
            "file under /etc/systemd/system/, then `systemctl daemon-reload`), "
            "or point [<root>.governance].cgroup_parent at a slice that "
            "already exists:\n" + "\n".join(missing)
        )

    if inadequate:
        # S10.7 — exit_on policy, not a bare raise: a broken mem_min ancestor
        # chain is a real, worth-surfacing-loudly gap, but SOME real
        # protection may still be in effect one level down (mem_limit,
        # blkio caps) even though this specific floor is a no-op — an
        # operator who already knows about the host-side gap (S15.16) may
        # legitimately want to proceed anyway. Default exit_on=ERROR means
        # this WARN does NOT abort; ciu.exit_on=WARN makes it fail-fast.
        warn_policy.warn_or_raise(
            "[S15.16] governance declares mem_min (a memory floor) for a stack "
            "whose resolved cgroup slice does not carry a matching MemoryMin= "
            "(cgroup-v2 memory.min). cgroup_parent only PLACES a container "
            "under the named slice (S15.8) — CIU never configures the slice's "
            "own resource properties. Add a matching MemoryMin= to the slice's "
            "systemd unit (e.g. a drop-in under /etc/systemd/system/<slice>.d/, "
            "then `systemctl daemon-reload`) — a host-side companion such as "
            "mdt-cockpit's host-setup can provision this, "
            "but CIU never depends on one being present — or lower/remove the "
            "mem_min declaration if no floor is actually required. Set "
            "ciu.exit_on = \"WARN\" to make warnings fatal, or "
            "\"NEVER\" to always proceed:\n"
            + "\n".join(inadequate)
            , severity="WARN", config=config,
        )


# ===========================================================================
# Health gate (S7.7 / S7.8)
# ===========================================================================


def _inspect_state(name: str) -> Optional[dict]:
    """Return a container's docker-inspect ``.State`` dict, or None if missing.

    S7.8 — exact container name (anchored at the engine level by construction:
    the name is the full ``{project}-{env}-{service}``).
    """
    try:
        result = procutil.docker(
            ["inspect", "--format", "{{json .State}}", name], check=False
        )
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    out = (result.stdout or "").strip()
    if not out:
        return None
    import json

    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


def run_health_gate(
    config: dict,
    service_names: list[str],
    *,
    timeout_s: float,
    interval_s: float = 5.0,
) -> tuple[bool, dict]:
    """Poll the health gate for *service_names* (S7.7). Returns (passed, summary).

    Each name maps to container ``{project}-{env}-{name}``; the aggregate
    check_fn inspects every container each poll and classifies it
    (deploy_pkg.health.classify). pending/unhealthy/not_found FAIL (S7.7).
    """
    names = {name: container_name(config, name) for name in service_names}

    container_timeouts = {cname: timeout_s for cname in names.values()}
    return run_container_health_gate(container_timeouts, interval_s=interval_s)


def run_container_health_gate(
    container_timeouts: dict[str, float],
    *,
    interval_s: float = 5.0,
) -> tuple[bool, dict]:
    """Poll exact Docker containers and return the S7.7 gate result.

    *container_timeouts* maps each container name to its OWN timeout in
    seconds (CIU-QOL-8): each target is polled up to its own deadline within
    one shared poll loop, so one slow-but-legitimate service's deadline can
    no longer mask a fast, genuinely broken service's failure (nor can a
    short global timeout spuriously fail the slow one).

    Orchestration actions resolve these names from the rendered Compose model;
    they must not infer a runtime identity from a phase's human-readable
    ``name``.  ``run_health_gate`` remains the small service-suffix adapter
    used by callers that already have an unambiguous CIU service identity.
    """

    def check_fn() -> dict[str, str]:
        statuses: dict[str, str] = {}
        for cname in container_timeouts:
            statuses[cname] = health_pkg.classify(_inspect_state(cname))
        return statuses

    return health_pkg.wait_for_gate_per_target(
        check_fn, container_timeouts, interval_s=interval_s
    )


#: Docker's own documented HEALTHCHECK defaults, used when a compose service
#: declares a healthcheck but omits these fields. They are READ facts about
#: what the daemon will do, not invented numbers (CIU-67).
DOCKER_HEALTHCHECK_DEFAULT_INTERVAL_S = 30.0
DOCKER_HEALTHCHECK_DEFAULT_RETRIES = 3
DOCKER_HEALTHCHECK_DEFAULT_START_PERIOD_S = 0.0

#: The S7.7 gate budget for a container whose healthcheck declares no timings
#: at all — Docker's own defaults, folded through the same derivation below
#: (0s grace + 3 retries × 30s = 90s). Also the fallback budget for CIU-68's
#: provisioning-requirement poll, which probes a container in ANOTHER stack
#: whose compose model this phase's render does not carry.
DEFAULT_GATE_BUDGET_S = (
    DOCKER_HEALTHCHECK_DEFAULT_START_PERIOD_S
    + DOCKER_HEALTHCHECK_DEFAULT_RETRIES * DOCKER_HEALTHCHECK_DEFAULT_INTERVAL_S
)


def derive_gate_budget_s(definition: dict) -> float:
    """One compose service definition → its own S7.7 gate budget, in seconds.

    CIU-67. ``[deploy.health].timeout`` was being read for two semantically
    incompatible jobs with no distinct key: (1) the Docker ``HEALTHCHECK``
    field — how long ONE probe attempt may run, correctly a few seconds; and
    (2) the S7.7 inter-phase gate's OVERALL budget for a container to reach
    ``healthy`` at all, which needs to be on the order of that container's
    grace period. A consumer authoring ``timeout = "5s"`` with only meaning
    (1) in mind — and the field's own interval/timeout/retries/start_period
    shape IS Docker's HEALTHCHECK syntax, so nothing hints otherwise —
    silently set meaning (2) to five seconds.

    The budget is DERIVED, not defaulted: ``start_period + retries ×
    interval`` off the container's own declared healthcheck. That is Docker's
    own worst case for a container still legitimately converging — the full
    grace period during which failures do not count, plus the consecutive
    retries it takes for a post-grace probe sequence to become conclusive.
    Fields the healthcheck omits fall back to Docker's documented defaults
    (the daemon's behaviour, a read fact).

    A service declaring NO healthcheck at all gets
    :data:`DEFAULT_GATE_BUDGET_S`, which it never actually waits on: such a
    container classifies as ``no-healthcheck``, a READY status that resolves
    on the gate's very first poll.
    """
    healthcheck = definition.get("healthcheck")
    if not isinstance(healthcheck, dict):
        return DEFAULT_GATE_BUDGET_S
    raw_start_period = healthcheck.get("start_period")
    start_period = (
        DOCKER_HEALTHCHECK_DEFAULT_START_PERIOD_S if raw_start_period is None
        else _seconds(raw_start_period, default=DOCKER_HEALTHCHECK_DEFAULT_START_PERIOD_S)
    )
    raw_interval = healthcheck.get("interval")
    interval = (
        DOCKER_HEALTHCHECK_DEFAULT_INTERVAL_S if raw_interval is None
        else _seconds(raw_interval, default=DOCKER_HEALTHCHECK_DEFAULT_INTERVAL_S)
    )
    raw_retries = healthcheck.get("retries")
    try:
        retries = int(raw_retries) if raw_retries is not None else DOCKER_HEALTHCHECK_DEFAULT_RETRIES
    except (TypeError, ValueError):
        warn(
            f"could not parse healthcheck retries {raw_retries!r}; using "
            f"{DOCKER_HEALTHCHECK_DEFAULT_RETRIES}"
        )
        retries = DOCKER_HEALTHCHECK_DEFAULT_RETRIES
    if retries < 1:
        retries = DOCKER_HEALTHCHECK_DEFAULT_RETRIES
    return start_period + retries * interval


def resolve_gate_timeout_s(config: dict) -> Optional[float]:
    """``[deploy.health].gate_timeout`` in seconds, or ``None`` when undeclared.

    CIU-67's distinct key for the S7.7 gate's overall wait budget. ``None``
    means "derive per container" (:func:`derive_gate_budget_s`) rather than
    "use zero" — an absent key is not a value.

    ``[deploy.health].timeout`` is deliberately NOT consulted here: that key
    is the per-probe Docker HEALTHCHECK duration and reusing it as a gate
    budget is the defect CIU-67 exists to close.
    """
    raw = config.get("deploy", {}).get("health", {}).get("gate_timeout")
    if raw is None:
        return None
    return _seconds(raw, default=DEFAULT_GATE_BUDGET_S)


def resolve_selection_health_containers(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    *,
    default_timeout_s: Optional[float],
) -> dict[str, float]:
    """Resolve exact health-gate targets from selected stacks' Compose models.

    A phase service ``name`` is presentation text for operator output, not a
    container identifier.  One phase entry may also deploy several Compose
    services.  The only authoritative static identities are therefore the
    ``services.*.container_name`` values in the rendered Compose file.

    Services guarded by Compose ``profiles`` are included only when their
    profile intersects the profiles active for that phase entry.  Ambiguous or
    missing identities fail closed with an authoring error instead of polling
    a fabricated container name until timeout.

    Returns a ``{container_name: timeout_s}`` mapping (CIU-QOL-8). Each
    container's budget resolves most-specific-first (CIU-67):

    1. the phase entry's own ``health_timeout`` override (the per-service
       escape hatch, unchanged — parsed via the existing ``_seconds()``);
    2. *default_timeout_s* — ``[deploy.health].gate_timeout`` when the
       operator declared one, applying to every container in the selection;
    3. otherwise DERIVED per container from its own compose healthcheck by
       :func:`derive_gate_budget_s`.

    *default_timeout_s* of ``None`` selects step 3. Before CIU-67 this
    parameter was ``[deploy.health].timeout`` — the per-PROBE Docker
    HEALTHCHECK duration — which meant a correct 5s probe timeout silently
    became a 5s overall gate budget for a container whose own declared grace
    period was four minutes.
    """
    import yaml

    from .config_constants import CIU_COMPOSE_OUTPUT, SHIPPED_COMPOSE

    resolved: dict[str, float] = {}
    seen: set[str] = set()

    for entry in selection:
        stack_dir = (repo_root / entry["path"]).resolve()
        service_cfg = entry["service"]
        if not phases_pkg.service_health_enabled(service_cfg):
            continue
        raw_override = phases_pkg.service_health_timeout(service_cfg)
        entry_timeout_s: Optional[float] = (
            _seconds(raw_override, default=default_timeout_s or DEFAULT_GATE_BUDGET_S)
            if raw_override is not None
            else default_timeout_s
        )
        shipped = phases_pkg.service_shipped(service_cfg)
        compose_name = SHIPPED_COMPOSE if shipped else CIU_COMPOSE_OUTPUT
        compose_path = stack_dir / compose_name
        if not compose_path.is_file():
            source_kind = "shipped" if shipped else "rendered"
            raise ValueError(
                f"[S7.7] Cannot resolve health targets for stack '{entry['path']}': "
                f"no {source_kind} {compose_name}"
                + ". Run 'ciu render' (or deploy the stack) first."
            )

        try:
            compose = yaml.safe_load(compose_path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            raise ValueError(
                f"[S7.7] Cannot read Compose model for stack '{entry['path']}': {exc}"
            ) from exc

        if not isinstance(compose, dict):
            raise ValueError(
                f"[S7.7] Compose model for stack '{entry['path']}' must be a mapping."
            )

        services = compose.get("services")
        if not isinstance(services, dict) or not services:
            raise ValueError(
                f"[S7.7] Compose model for stack '{entry['path']}' has no services."
            )

        active_profiles = set(profile.compose_profiles)
        active_profiles.update(service_cfg.get("profiles") or [])
        active_count = 0
        for compose_service, definition in services.items():
            if not isinstance(definition, dict):
                raise ValueError(
                    f"[S7.7] Compose service '{compose_service}' in stack "
                    f"'{entry['path']}' must be a mapping."
                )
            declared_profiles = definition.get("profiles")
            if declared_profiles is not None:
                if not isinstance(declared_profiles, list) or not all(
                    isinstance(value, str) for value in declared_profiles
                ):
                    raise ValueError(
                        f"[S7.7] Compose service '{compose_service}' in stack "
                        f"'{entry['path']}' has invalid profiles; expected a list of strings."
                    )
                if not active_profiles.intersection(declared_profiles):
                    continue

            active_count += 1
            cname = definition.get("container_name")
            if not isinstance(cname, str) or not cname.strip() or "$" in cname:
                raise ValueError(
                    f"[S7.7] Cannot resolve an exact health target for Compose service "
                    f"'{compose_service}' in stack '{entry['path']}': set a concrete "
                    "container_name in the rendered Compose model."
                )
            cname = cname.strip()
            if cname not in seen:
                seen.add(cname)
                # CIU-67: with no explicit override at either level, the
                # budget comes from THIS container's own declared healthcheck
                # — a derivation, never `[deploy.health].timeout`.
                resolved[cname] = (
                    entry_timeout_s if entry_timeout_s is not None
                    else derive_gate_budget_s(definition)
                )

        if active_count == 0:
            raise ValueError(
                f"[S7.7] Stack '{entry['path']}' has no services active for Compose "
                f"profiles {sorted(active_profiles)}."
            )

    return resolved


def _print_health_summary(summary: dict) -> None:
    """Print the bucket summary (S7.7)."""
    info("Health gate buckets:")
    for bucket in ("healthy", "pending", "unhealthy", "no_healthcheck", "not_found"):
        members = summary.get(bucket, [])
        if members:
            info(f"  {bucket}: {', '.join(members)}")
        else:
            info(f"  {bucket}: -")
    pending = summary.get("pending", [])
    if pending:
        warn(
            "Containers still in 'starting' state — they may still be within "
            "their start_period. If the service is up, the probe may be misconfigured "
            "(e.g. references a tool the image lacks). "
            f"Inspect with: docker logs {pending[0]}"
        )
        warn("  Run 'ciu status --preflight' to probe image/tool availability.")


# ===========================================================================
# ACTIONS — each returns an int exit code; NO sys.exit (S7.3)
# ===========================================================================


def action_render_toml(repo_root: Path, profile: profiles_pkg.Profile, selection: list[dict]) -> int:
    """--render-toml: render the global chain + every selected stack (S8.3 step 3)."""
    info("=" * 60)
    info("RENDER-TOML: rendering global + selected stack configs")
    info("=" * 60)
    info(f"Rendered global config: {repo_root / GLOBAL_CONFIG_RENDERED}")
    rendered = render_selected_stacks(
        repo_root, profile, selection,
        ciu_context=profiles_pkg.render_ciu_context(profile, selection),
    )
    if not rendered:
        warn("No stacks selected to render")
        return 0
    for rel in sorted(rendered):
        info(f"  rendered: {rel}/{STACK_CONFIG_RENDERED}")
    success(f"Rendered {len(rendered)} stack config(s)")
    return 0


def _implicit_stack_remedy(repo_root: Path) -> Optional[str]:
    """Why an empty selection deserves a refusal here, or ``None`` (CIU-231).

    The reported case: ``ciu up`` with no ``--dir``, run from inside one stack
    directory of a MULTI-stack root, selected nothing (that stack is not part of
    the root's active profile) and exited 0 after a warning, so automation saw a
    successful deploy. The selection is a profile fact, so the remedy is to name
    the stack: ``--dir .``. A single-stack root selects its stack already (the
    selection is not empty), and a genuinely empty profile — every service
    disabled — keeps the rc-0 no-op it had. Read from the INVOCATION directory,
    never from the resolved root.
    """
    root = Path(repo_root).resolve()
    cwd = Path.cwd().resolve()
    if cwd == root:
        return None                      # invoked at the root: nothing to name
    try:
        cwd.relative_to(root)
    except ValueError:
        return None                      # invoked outside this root: not our case
    if not (
        (cwd / STACK_CONFIG_DEFAULTS).is_file() or (cwd / SHIPPED_COMPOSE).is_file()
    ):
        return None                      # not a stack directory
    return (
        f"{cwd} is a stack directory of this root, and an interactive `ciu up` "
        "there selects the root profile's stacks, not this one; run "
        "`ciu up --dir .` in that directory to deploy it"
    )


# CIU-251: the stable reason token for the OWN-ROOT arm below. Two different
# arms can both refuse, so a witness has to be able to say WHICH one fired
# without matching prose; CIU-231(a)'s arm keeps its own `[S10.3]` token.
OWN_ROOT_EMPTY_SELECTION_TOKEN = "[CIU-251]"


_STACK_AT_GLOBAL_ROOT_MARKERS = (STACK_CONFIG_DEFAULTS, SHIPPED_COMPOSE)


def _own_root_empty_selection_remedy(
    repo_root: Path, profile: profiles_pkg.Profile
) -> Optional[str]:
    """Why an OWN-ROOT's empty selection deserves a refusal, or ``None`` (CIU-251).

    The reported case: a root declaring ``[ciu] standalone_root = true`` whose
    ONE stack sits AT THE ROOT ITSELF (``ciu.defaults.toml.j2``, or the shipped
    ``docker-compose.yml`` — five live specimens measured 2026-12-16), declaring
    NEITHER ``[deploy.phases]`` nor ``[deploy.profiles]``. Nothing in that root
    can select anything, so a bare ``ciu up`` warned and exited 0: automation saw
    a successful deploy that deployed nothing. ``ciu up --dir .`` deploys it.

    CIU-231(a)'s arm cannot cover this shape — it opens with ``cwd == root ->
    None``, and here the invocation directory IS the root — so this is a second,
    narrower arm in the same ``if not grouped:`` branch rather than a widening of
    that one (widening it would also refuse a genuinely stackless root, which has
    nothing to name).

    Every clause is read from the RESOLVED root, never from prose: the
    standalone flag and the two declarations come from ``profile.config`` (this
    invoke's merged chain), the markers from the root's own directory listing.

    KNOWN LIMIT (deliberate, safe direction): "no ``[deploy.profiles]`` declared"
    is a DECLARATION test inside an otherwise structural predicate. A root that
    later declares an EMPTY default profile AND keeps a stack at the root goes
    silently INERT here rather than wrong — it keeps today's rc-0 no-op. That is
    also why an empty ``[deploy.phases]``/``[deploy.profiles]`` TABLE counts as
    declared: the question is whether the operator expressed a selection model,
    not whether it currently selects anything.
    """
    config = profile.config if isinstance(profile.config, dict) else {}
    ciu_cfg = config.get("ciu") or {}
    deploy_cfg = config.get("deploy") or {}
    if ciu_cfg.get("standalone_root") is not True:
        return None                      # not a standalone (own-stack) root
    if "phases" in deploy_cfg:
        return None                      # declared: the profile chain is the model
    if "profiles" in deploy_cfg:
        return None                      # declared, even if it selects nothing
    marker = next(
        (repo_root / name for name in _STACK_AT_GLOBAL_ROOT_MARKERS
         if (repo_root / name).is_file()),
        None,
    )
    if marker is None:
        return None                      # no stack at the root: nothing to name
    return (
        f"this root is `standalone_root = true` and its stack is AT THE ROOT"
        f" ({marker.name}), but it declares no [deploy.phases] and no"
        " [deploy.profiles], so a profile-based `ciu up` selects nothing; run"
        f" `ciu up --dir .` in {repo_root} to deploy that stack"
    )


def mode_repeat_refusal_preflight(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    *,
    mode_name: Optional[str],
) -> None:
    """CIU-255 — refuse a completed one-time mode BEFORE this run's first stack starts.

    ``engine.main_execution`` evaluates the same refusal (S7.12) before THAT
    stack's own first Docker mutation, which is what makes ``ciu up --dir``
    safe. Profile mode runs one ``main_execution`` per selected stack, so that
    per-stack placement lets stack 1 start and THEN refuse on stack 2, leaving
    the operator a partial run plus a config refusal. This is the CIU-200 /
    CIU-141 shape applied to the CIU-249 question: ask it for EVERY stack that
    will be deployed first, then refuse before the first one starts.

    The mode is resolved ONCE for the whole selection, from the root's own
    rendered global config (``[deploy.modes.<name>]`` is a root declaration).
    A shipped stack renders no CIU template, so no mode selects it and no mode
    is repeated there — the engine says the same thing per stack.

    The refusal names every offending stack, so a multi-stack run reports the
    whole set in one pass instead of one stack per retry. ``--dry-run`` is
    refused too: the command itself is the repeat (the engine's rule).
    ``engine.main_execution`` KEEPS its check as the second line of defence.
    """
    mode = config_model.resolve_mode(profile.config, mode_name)
    if mode is None:
        return
    refusals: list[str] = []
    for entry in selection:
        if phases_pkg.service_shipped(entry["service"]):
            continue
        reason = mode_record.repeat_refusal(
            (repo_root / entry["path"]).resolve(), mode.name, mode.repeat,
        )
        if reason is not None:
            refusals.append(f"{entry['path']}: {reason}")
    if refusals:
        raise ValueError(
            "[CIU-255] deploy refuses before the first stack starts, so nothing "
            "was deployed:\n" + "\n".join(refusals)
        )


def action_deploy(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    *,
    mode_name: Optional[str] = None,
    dry_run: bool,
    ignore_errors: bool,
    health_after_phase: bool,
    update_cert_permission: bool,
    rendered: Optional[dict[str, dict]] = None,
    no_preflight: bool = False,
) -> int:
    """--deploy: run each phase in numeric order, in-process (S7.3 / S8.3).

    For each enabled service the engine pipeline runs via
    engine.main_execution(working_dir=stack, dry_run=..., yes=True,
    compose_profiles=service.profiles + profile.compose_profiles). A non-success
    result fails the phase: remaining services and all later phases are skipped
    (S7.3). ``--ignore-errors`` keeps going but the return is still 1.

    With *health_after_phase* (S7.7) the health gate runs after each
    successfully-started phase; a gate failure is treated as a phase failure.

    CIU-231: an empty selection from inside a stack directory of this root is a
    REFUSAL (rc 2, with the remedy), not the rc-0 warning it used to print.

    CIU-251: an empty selection in an OWN-ROOT — ``standalone_root = true``, its
    stack AT the root, no ``[deploy.phases]``/``[deploy.profiles]`` declared — is
    a REFUSAL too (rc 2, ``OWN_ROOT_EMPTY_SELECTION_TOKEN``, the ``--dir .``
    remedy). It used to be the rc-0 no-op, which reported success for a deploy
    that did nothing. Every other empty selection keeps the no-op.

    *mode_name* (CIU-249 carve (a)) is the ``--mode`` the invocation named,
    threaded to every stack's render (``_run_stack`` -> ``main_execution``).
    ``None`` means "no flag": each stack's render applies the root's declared
    ``[deploy] default_mode``. Resolution and the unknown-mode refusal happen
    in ``main_execution``, before any Docker mutation.

    CIU-255: the completed one-time mode refusal is evaluated for the WHOLE
    selection first (:func:`mode_repeat_refusal_preflight`), so profile mode
    cannot deploy stack 1 and then refuse on stack 2. The engine's own per-stack
    check stays as the second line of defence.
    """
    info("=" * 60)
    info(f"DEPLOY: profile={profile.name or '(default/all)'}  dry_run={dry_run}")
    info("=" * 60)

    grouped = group_by_phase(selection)
    if not grouped:
        remedy = _implicit_stack_remedy(repo_root)
        if remedy is not None:
            error(f"[S10.3] nothing to deploy: {remedy}")
            return 2
        own_root_remedy = _own_root_empty_selection_remedy(repo_root, profile)
        if own_root_remedy is not None:
            error(f"{OWN_ROOT_EMPTY_SELECTION_TOKEN} nothing to deploy: {own_root_remedy}")
            return 2
        warn("No phases/stacks selected to deploy")
        return 0

    env = profile_env(profile)
    primary_image_map: set[str] | None = None

    def primary_image_references() -> set[str]:
        nonlocal primary_image_map
        if primary_image_map is None:
            primary_image_map = resolve_primary_image_references(repo_root)
        return primary_image_map

    # S3.12 / CIU-44: one selection-facts snapshot for every render/hook of
    # this deploy — the FULL selected set, not per-stack slices.
    ciu_ctx = profiles_pkg.render_ciu_context(profile, selection)
    # CIU-255: ask the one-time-mode question for EVERY selected stack BEFORE
    # the first one starts. The per-stack engine check below is the second
    # line of defence; this is what keeps profile mode atomic.
    mode_repeat_refusal_preflight(
        repo_root, profile, selection, mode_name=mode_name,
    )
    # CIU-67: the GATE's budget, not `[deploy.health].timeout` (that key is
    # one probe attempt's duration). None here means "derive per container".
    default_timeout_s = resolve_gate_timeout_s(profile.config)

    deployed: list[str] = []
    failed: list[str] = []
    skipped: list[str] = []
    had_failure = False
    stop_remaining = False

    for phase_key, entries in grouped:
        if stop_remaining:
            for e in entries:
                skipped.append(e["path"])
            info(f">>> SKIP phase {phase_key} ({len(entries)} stack(s)) — earlier phase failed")
            continue

        info("#" * 60)
        info(f">>> PHASE {phase_key} — {len(entries)} stack(s)")
        info("#" * 60)
        phase_failed = False
        started_in_phase: list[dict] = []

        # Per-phase provisioning preflight: probe THIS phase's requires now that
        # earlier phases are up (replaces the old once-up-front probe, which could
        # never pass on a greenfield 'ciu up'). Skipped in dry-run (nothing is
        # actually running to probe) and under --no-preflight.
        if rendered is not None and not no_preflight and not dry_run:
            try:
                provisioning_preflight(
                    repo_root, profile, entries, rendered,
                    no_preflight=False, lint=False, probe=True,
                )
            except ValueError as exc:
                error(str(exc))
                had_failure = True
                phase_failed = True
                for e in entries:
                    failed.append(e["path"])
                if not ignore_errors:
                    stop_remaining = True
                continue

        for entry in entries:
            if phase_failed and not ignore_errors:
                skipped.append(entry["path"])
                continue

            stack_dir = (repo_root / entry["path"]).resolve()
            svc = entry["service"]
            compose_profiles = list(svc.get("profiles", [])) + list(profile.compose_profiles)
            svc_env = dict(env)
            for k, v in (svc.get("env_overrides") or {}).items():
                svc_env[k] = str(v)
            shipped = phases_pkg.service_shipped(svc)

            shipped_note = " [shipped]" if shipped else ""
            info(f"--- deploying {entry['path']} (service '{entry['name']}'){shipped_note} ---")

            # S15.23 (CIU-94b) — LIVE mem_min admission control, immediately
            # before this stack starts, so it sees occupants that earlier
            # entries in THIS run have already brought up. Guarded exactly the
            # way the per-phase provisioning_preflight above is: nothing to
            # admit into in dry-run, and --no-preflight skips it as a static
            # gate the operator explicitly broke glass on.
            if rendered is not None and not no_preflight and not dry_run:
                try:
                    mem_min_admission_check(repo_root, entry, rendered, profile.config)
                except ValueError as exc:
                    error(str(exc))
                    failed.append(entry["path"])
                    had_failure = True
                    phase_failed = True
                    if not ignore_errors:
                        stop_remaining = True
                    continue

            if not dry_run:
                # CIU-205: record the guarded selection immediately before the
                # first stack starts (shipped stacks never reach the engine's
                # own write), after every refusal-capable preflight of that
                # stack; re-checked before each later stack, so a concurrent
                # conflicting run that recorded first stops this one here.
                selection_record.enforce(
                    repo_root, profile.config, ciu_ctx["selected_profiles"], write=True,
                )
            # CIU-208: the active profile's topology override reaches the
            # per-stack render; passed only when present so every caller
            # without one keeps its exact call shape.
            override_kwargs = (
                {"topology_overrides": profile.topology_overrides}
                if profile.topology_overrides else {}
            )
            ok = _run_stack(
                stack_dir,
                env=svc_env,
                compose_profiles=compose_profiles,
                mode_name=mode_name,
                dry_run=dry_run,
                update_cert_permission=update_cert_permission,
                shipped=shipped,
                ciu_context=ciu_ctx,
                primary_image_references=primary_image_references,
                **override_kwargs,
            )
            if ok:
                deployed.append(entry["path"])
                started_in_phase.append(entry)
                # S15.23 (CIU-94a) — the containers are running and the
                # compose file is on disk, so the declared floor can now be
                # applied to each container's OWN transient scope. Guarded
                # only by dry_run (nothing to inject onto), deliberately NOT
                # by no_preflight: that flag skips static GATES, it does not
                # disable governance injection itself.
                if rendered is not None and not dry_run:
                    apply_mem_min_injections(repo_root, entry, rendered, profile.config)
            else:
                failed.append(entry["path"])
                had_failure = True
                phase_failed = True
                error(f"stack '{entry['path']}' failed to start (S7.3) — phase {phase_key} FAILED")
                if not ignore_errors:
                    stop_remaining = True

        # Health gate after a successfully-started phase (S7.7).
        if health_after_phase and started_in_phase and not dry_run and not phase_failed:
            container_timeouts = resolve_selection_health_containers(
                repo_root, profile, started_in_phase,
                default_timeout_s=default_timeout_s,
            )
            if not container_timeouts:
                info(
                    f">>> Health gate for phase {phase_key}: no health-enabled "
                    "containers selected; passing"
                )
                passed = True
            else:
                info(
                    f">>> Health gate for phase {phase_key} "
                    f"({len(container_timeouts)} container(s))"
                )
                passed, summary = run_container_health_gate(container_timeouts)
                _print_health_summary(summary)
            if not passed:
                error(f"[S7.7] health gate FAILED for phase {phase_key}")
                had_failure = True
                phase_failed = True
                for e in started_in_phase:
                    # Every started entry is appended to ``deployed`` together
                    # in the successful-start path above; preserve that
                    # invariant instead of silently masking a broken plan.
                    deployed.remove(e["path"])
                    failed.append(e["path"])
                if not ignore_errors:
                    stop_remaining = True

    _print_deploy_summary(deployed, failed, skipped)
    return 1 if had_failure else 0


def _run_stack(
    stack_dir: Path,
    *,
    env: dict,
    compose_profiles: list[str],
    mode_name: Optional[str] = None,
    dry_run: bool,
    update_cert_permission: bool,
    shipped: bool = False,
    ciu_context: Optional[dict] = None,
    primary_image_references: Callable[[], set[str]] | None = None,
    topology_overrides: Optional[dict] = None,
) -> bool:
    """Run engine.main_execution for one stack in-process. Returns success bool.

    *topology_overrides* (CIU-208): the active profile's accumulated
    ``topology_overrides``, handed to the engine so the stack render applies
    the same ``topology.*`` values preflight and ``ciu resolve`` report. A
    shipped stack renders nothing and receives none.

    *mode_name* (CIU-249 carve (a)): the ``--mode`` the invocation named,
    resolved by the engine against this root's ``[deploy.modes.<name>]``
    declaration on every NON-shipped render. A shipped stack renders no CIU
    template, so a mode has nothing to select there — it says so instead of
    silently ignoring the flag.

    The engine restores cwd and never mutates env (S8.4). Profile env_overrides
    reach the compose process via *env*: we apply them to os.environ-derived
    *env* only for the duration of this call (saved/restored), because the
    engine reads os.environ for the compose process env. No permanent mutation.
    """
    if not stack_dir.is_dir():
        error(f"stack directory not found: {stack_dir}")
        return False

    # Temporarily overlay env_overrides onto os.environ for this in-process
    # call (engine.composefile.compose_process_env reads os.environ); restore
    # after — never a permanent mutation (S8.4 / no-environ-mutation rule).
    saved: dict[str, Optional[str]] = {}
    for k, v in env.items():
        if os.environ.get(k) != v:
            saved[k] = os.environ.get(k)
            os.environ[k] = v
    try:
        if shipped:
            if mode_name is not None:
                # CIU-249: a shipped stack renders no ciu template, so the mode
                # has no file set to select. Announce it per stack rather than
                # let a root-wide `--mode` silently skip this one.
                warn(
                    f"[CIU-249] mode '{mode_name}' does not apply to shipped "
                    f"stack {stack_dir}: it renders no CIU template"
                )
            result = engine.run_shipped(
                working_dir=stack_dir,
                dry_run=dry_run,
                update_cert_permission=update_cert_permission,
                compose_profiles=compose_profiles or None,
                primary_image_references=primary_image_references,
            )
        else:
            override_kwargs = (
                {"topology_overrides": topology_overrides} if topology_overrides else {}
            )
            result = engine.main_execution(
                working_dir=stack_dir,
                mode_name=mode_name,
                dry_run=dry_run,
                yes=True,
                update_cert_permission=update_cert_permission,
                compose_profiles=compose_profiles or None,
                ciu_context=ciu_context,
                primary_image_references=primary_image_references,
                **override_kwargs,
            )
    except engine.ComposeError as exc:
        error(str(exc))
        return False
    except (engine.DependencyError, engine.DooDPreflightError, WorkspaceEnvError) as exc:
        # Environment/bootstrap failures are fatal to the whole run; re-raise so
        # main() maps them to exit 3.
        raise exc
    finally:
        for k, prev in saved.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev

    return result.get("status") == "success"


def _print_deploy_summary(deployed: list[str], failed: list[str], skipped: list[str]) -> None:
    info("=" * 60)
    info("DEPLOY SUMMARY")
    info(f"  deployed: {len(deployed)}")
    for d in deployed:
        info(f"    + {d}")
    info(f"  failed:   {len(failed)}")
    for f in failed:
        info(f"    x {f}")
    info(f"  skipped:  {len(skipped)}")
    for s in skipped:
        info(f"    - {s}")
    info("=" * 60)
    if failed or skipped:
        error("deployment did not complete cleanly")
    else:
        success("all selected stacks deployed")


def action_healthcheck(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
) -> int:
    """--healthcheck: run the health gate over the whole selection (S7.7)."""
    info("=" * 60)
    info("HEALTHCHECK: gating all selected services (S7.7)")
    info("=" * 60)
    if not selection:
        warn("No services selected to check")
        return 0
    container_timeouts = resolve_selection_health_containers(
        repo_root, profile, selection,
        default_timeout_s=resolve_gate_timeout_s(profile.config),  # CIU-67
    )
    if not container_timeouts:
        info("No health-enabled containers selected; health gate passes")
        return 0
    passed, summary = run_container_health_gate(container_timeouts)
    _print_health_summary(summary)
    if passed:
        success("health gate passed")
        return 0
    error("[S7.7] health gate failed")
    return 1


def action_healthcheck_preflight(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    *,
    strict: bool = False,
) -> int:
    """--preflight: probe healthcheck tool availability in service images.

    Reads the rendered compose file (ciu.compose.yml or docker-compose.yml) for
    each selected stack and checks whether the tools referenced in
    CMD/CMD-SHELL healthcheck.test entries exist in the declared image.

    Returns 0 (with WARNs) unless --strict is set, in which case any missing
    tool is a hard failure (exit 1). Requires Docker to be running and images
    to be available locally (pull or already present).
    """
    from .config_constants import CIU_COMPOSE_OUTPUT, SHIPPED_COMPOSE
    from .deploy_pkg.health import preflight_probe

    info("=" * 60)
    info("PREFLIGHT: probing healthcheck tool availability in images")
    info("=" * 60)

    compose_paths: list[Path] = []
    for entry in selection:
        stack_dir = (repo_root / entry["path"]).resolve()
        for fname in (CIU_COMPOSE_OUTPUT, SHIPPED_COMPOSE):
            cp = stack_dir / fname
            if cp.exists():
                compose_paths.append(cp)
                info(f"  found: {entry['path']}/{fname}")
                break
        else:
            warn(f"  no compose file in {entry['path']} — run 'ciu render' first")

    if not compose_paths:
        warn("No rendered compose files found. Run 'ciu render' before --preflight.")
        return 0

    warnings = preflight_probe(compose_paths, warn_fn=warn, info_fn=info)

    if not warnings:
        success("Preflight probe passed — all healthchecks reference available tools")
        return 0

    count = len(warnings)
    if strict:
        error(f"Preflight probe: {count} issue(s) found (--strict → exit 1)")
        return 1
    warn(f"Preflight probe: {count} potential issue(s). Use --strict to fail the build.")
    return 0


# ===========================================================================
# `ciu check` — full config-validation pipeline (CIU-QOL-12 / S13.4a)
# ===========================================================================

CHECK_SCHEMA_VERSION = 1

#: Ordered stage names in ``ciu check``'s report, matching the V8 proposal's
#: §2.7 stage table (docs/CIU-V8-TESTING-GATE-PROPOSAL.md).
#:
#: Stage 7 (``"registry"``) landed in ciu-P19 as
#: :func:`provisioning.validate_registries`. It is a GLOBAL-scope stage, not a
#: per-stack one — see the note at its call site in :func:`action_check` — so
#: it is the one stage whose findings carry no ``stack`` key. ``ciu check``
#: now implements proposal stages 1-12; SPEC S13.4a/S13.4b say exactly what
#: stage 7 does and does NOT validate.
#:
#: Stage 13 (``"service-registry"``) landed in ciu-P22 (S3.15, V8-PREP-3
#: narrowed) — a WARN-only, GLOBAL-scope, registry-declaration-gated
#: cross-check of the `[service.<name>]` identity registry (S3.14) against
#: what the current profile/phase selection actually deploys. It is NOT
#: part of the V8 proposal's own §2.7 stage table (that table predates the
#: two-level stack.service hierarchy this stage cross-checks), so it is
#: appended last rather than interleaved, leaving stages 1-12's positions
#: and the existing `registry`/`hooks-load` adjacency (pinned by
#: test_ciu_provisioning.py's test_check_stage7_is_between_configfile_and_hooks_load)
#: undisturbed.
#:
#: Stages 14-16 landed in ciu-P46, appended last for the SAME reason stage 13
#: was — none of the three is part of the V8 proposal's own §2.7 stage table:
#:
#: * ``"vault-presence"`` (F7, S13.4d) — a stack declaring ASK_VAULT/
#:   GEN_TO_VAULT with no `topology.services.vault` used to fail only at
#:   RUNTIME (S4.16), after `ciu up` had already begun.
#: * ``"state-secrets"`` (S3.4a) — a secret-shaped key in a `[state]` table.
#:   An ordinary always-on rule, NOT a migration rule: it fires on any such key
#:   regardless of how it got there, which is what keeps a future hook from
#:   regressing back into `[state]` once ciu-P46 moved Vault's bootstrap token
#:   out of it.
#: * ``"migration"`` (S13.7) — the `ciu migration-check` rule registry's SECOND
#:   entry point (:mod:`ciu.migration_check` is the first). Registering it as
#:   an ordinary stage is what gives it automatic coverage on every `ciu up`
#:   through S13.4c's existing preflight, with no new invocation machinery at
#:   all. As a stage its findings feed `ciu check`'s OWN severity aggregation
#:   (WARN → note, ERROR → fail); the standalone verb keeps its own
#:   "any finding → non-zero" contract, and the two are deliberately different.
CHECK_STAGES: tuple[str, ...] = (
    "render",
    "shape",
    "secrets",
    "provisioning",
    "governance",
    "configfile",
    "registry",
    "hooks-required",
    "hooks-load",
    "hooks-preflight",
    "compose-render",
    "network-ownership",
    "leak-scan",
    "consumption",
    "service-registry",
    "vault-presence",
    "state-secrets",
    "migration",
)


#: The closed severity vocabulary a ``validate_config`` finding may declare
#: (S9.5, CIU-65). Deliberately a SUBSET of :mod:`warn_policy`'s
#: ``EXIT_ON_VALUES``: ``NEVER`` is a *threshold* ("abort at nothing"), not a
#: property a finding can have, so a hook declaring it is refused rather than
#: silently reinterpreted.
HOOK_FINDING_SEVERITIES = ("WARN", "ERROR")


def classify_hook_finding(item: object) -> tuple[str, str]:
    """One ``validate_config`` finding → ``(severity, message)`` — S9.5, CIU-65.

    Two accepted shapes, and the split is what gives a hook author a finding
    that is worth knowing without also being must-block:

    * a bare **message string** → ``("ERROR", message)``. This is the shape
      every hook returned before CIU-65 and its meaning is UNCHANGED: an
      ERROR blocks, exactly as today. Backward compatibility is the point,
      so nothing an existing hook returns changes weight.
    * a **2-element ``tuple`` or ``list``** ``(severity, message)`` whose
      severity is ``WARN`` or ``ERROR``. Lists are accepted alongside tuples
      because a hook that assembles findings from JSON or a comprehension
      naturally produces lists, and refusing those would be a trap with no
      safety value.

    Severity matching is **case- and whitespace-insensitive**
    (``str(value).strip().upper()``), the same normalization
    :func:`warn_policy._validate_exit_on` already applies to this exact
    vocabulary elsewhere in this codebase.

    An unrecognized severity RAISES rather than defaulting. Defaulting it to
    ERROR would be merely noisy, but defaulting it to WARN — or accepting
    anything truthy as WARN — would let a hook author's typo (``"warning"``,
    ``"Error!"``) silently downgrade a blocking finding to an advisory note:
    a masked default, invisible in every run that does not happen to hit it.
    Any other object still falls through to ``("ERROR", str(item))``, which
    is precisely what the pre-CIU-65 loop did to it, so an odd return value
    keeps failing closed instead of becoming newly acceptable.
    """
    if isinstance(item, (tuple, list)) and len(item) == 2:
        raw_severity, raw_message = item
        severity = str(raw_severity).strip().upper()
        if severity not in HOOK_FINDING_SEVERITIES:
            raise ValueError(
                f"validate_config declared severity {raw_severity!r}; S9.5 "
                f"accepts {' or '.join(HOOK_FINDING_SEVERITIES)} "
                "(case-insensitive) — the finding is refused rather than "
                "guessed at"
            )
        return severity, str(raw_message)
    return "ERROR", str(item)


class _CheckReport:
    """Ordered per-stage accumulator for ``ciu check`` (S13.4a).

    A stage is ``"pass"`` until something is recorded against it with
    :meth:`fail`; ``notes`` carry non-failing observations (a stage skipped
    for one stack because its directory is not on disk, a warning that does
    not change the verdict). The whole report renders to the versioned
    ``--json`` envelope via :meth:`document`, and the run's exit code is
    derived from :attr:`failed` alone — every new stage's failure is exit 2
    (S10.3 configuration/validation), never exit 1, which S13.4 reserves for
    ``--live``'s live probe failures.
    """

    def __init__(self) -> None:
        self._stages: dict[str, dict] = {
            name: {"stage": name, "status": "pass", "findings": [], "notes": []}
            for name in CHECK_STAGES
        }

    def fail(
        self,
        stage: str,
        message: str,
        *,
        stack: str | None = None,
        hook: str | None = None,
    ) -> None:
        """Record a failing finding against *stage* (marks the stage failed)."""
        entry = self._stages[stage]
        entry["status"] = "fail"
        finding: dict[str, str] = {"message": message}
        if stack is not None:
            finding["stack"] = stack
        if hook is not None:
            finding["hook"] = hook
        entry["findings"].append(finding)

    def note(
        self,
        stage: str,
        message: str,
        *,
        stack: str | None = None,
        hook: str | None = None,
    ) -> None:
        """Record a non-failing observation against *stage*.

        *hook* mirrors :meth:`fail`'s own key (CIU-65): a WARN-severity
        ``validate_config`` finding must name the hook that raised it just as
        an ERROR-severity one does, or the two tiers would carry different
        provenance for the same kind of finding.
        """
        note: dict[str, str] = {"message": message}
        if stack is not None:
            note["stack"] = stack
        if hook is not None:
            note["hook"] = hook
        self._stages[stage]["notes"].append(note)

    @property
    def failed(self) -> bool:
        return any(entry["status"] == "fail" for entry in self._stages.values())

    def findings(self) -> list[tuple[str, dict]]:
        """Every failing finding as ``(stage_name, finding)``, in stage order."""
        out: list[tuple[str, dict]] = []
        for name in CHECK_STAGES:
            for finding in self._stages[name]["findings"]:
                out.append((name, finding))
        return out

    def stages(self) -> list[dict]:
        """Every stage entry, in pipeline order."""
        return [self._stages[name] for name in CHECK_STAGES]

    def document(self, profile_name: str | None) -> dict:
        return {
            "schema_version": CHECK_SCHEMA_VERSION,
            "operation": "config-check",
            "status": "fail" if self.failed else "pass",
            "profile": profile_name,
            "stages": self.stages(),
        }


def _check_secret_file(name: str) -> Path:
    """``ctx.secret_file`` during ``ciu check`` — ALWAYS raises ``KeyError``.

    Design decision (ciu-P18, S13.4a): ``ciu check`` never materializes a
    secret, so no store file exists for ANY name — not even a correctly
    declared one. Handing back a path anyway would be a lie a hook could act
    on (it would ``open()`` a file that is not there and get a confusing
    ``FileNotFoundError`` from inside its own body instead of a clear "not
    available at check time" signal), so the callback refuses unconditionally
    rather than distinguishing declared-but-unmaterialized from undeclared.

    ``KeyError`` is deliberately the SAME failure mode S9.3 already documents
    for this callback ("Raises KeyError for unknown names"), so a hook that
    already guards ``ctx.secret_file`` with ``try/except KeyError`` degrades
    gracefully with no change. A ``validate_config`` that needs to know a
    secret is DECLARED reads the guarded config's secrets table instead — the
    :class:`~ciu.composefile.SecretGuard` entries are present there by name.
    """
    raise KeyError(
        f"[S9.3/S13.4a] secret_file({name!r}) is unavailable during `ciu check`: "
        "the check never materializes secrets, so no store file exists to name. "
        "Check that a secret is DECLARED via the guarded config's secrets table "
        "(guard objects are present by name); a preflight that needs a real "
        "materialized path cannot run at check time."
    )


def _workspace_identity(repo_root: Path) -> tuple[dict, bool]:
    """This workspace's ``[ciu.instance.generated]`` facts, by exact path (S3.12).

    The same lookup :func:`engine.main_execution` performs before building a
    HookContext, so a ``validate_config`` preflight sees the SAME
    ``ctx.instance_id`` / ``ctx.network`` a real ``run()`` would (CIU-41:
    hooks read identity from the context, never from ambient environment
    state). CIU-75 moved both twins from the legacy ``ciu.env`` export to the
    generated facts table, together, for exactly that reason. An absent
    ``ciu.instance.generated.toml`` (or one with no generated table) yields
    ``{}`` — the context fields then stay ``None``, exactly as during a real
    run outside a provisioned workspace.

    "Unreadable" is still all three ways the read can fail (CIU-62): an
    ``OSError``, a non-UTF-8 byte (``UnicodeDecodeError``) and a malformed
    table. The reader normalizes them to ``WorkspaceEnvError`` at the seam, so
    the one name here covers what three used to; before CIU-62 a non-UTF-8
    record escaped this handler and crashed ``ciu check`` with a raw traceback
    instead of degrading to the documented ``{}``.

    Returns ``(facts, identity_unreadable)`` (CIU-80): ``identity_unreadable``
    is ``True`` only when the record is PRESENT but could not be read/parsed —
    a genuinely ABSENT record returns ``({}, False)``, the same ``{}`` but a
    different, unambiguous state. The caller threads the flag onto
    :class:`~ciu.hooks_runner.HookContext.identity_unreadable` so a hook can
    tell the two states apart without either one becoming a refusal.

    **CIU-75 moved where that boundary falls, and moved it in CIU-80's own
    favour.** CIU-80's flag was gated on ``ciu.env``'s ``is_file()``, which
    answered "absent" — and therefore ``identity_unreadable=False`` — for a
    path that exists and cannot be read at all (a DIRECTORY where the record
    belongs, an unreadable mode). That is the absence-for-emptiness
    anti-pattern inside the very field that exists to separate absence from
    indeterminacy. The reader now decides: it raises for every present-but-
    unreadable form and returns ``{}`` only for a genuinely absent facts file
    or one carrying no generated table, so the flag is exactly true when
    CIU-80 says it should be.
    """
    facts_path = generated_facts_path(repo_root)
    try:
        return read_generated_facts(repo_root), False
    except WorkspaceEnvError as exc:
        # CIU-62 review ruling: the `{}` degradation stays (symmetry with
        # engine.py's real-run twin is the point), but it must not be
        # SILENT. Without this line the estate's own default test — "if this
        # default is wrong, does anything fail loudly?" — answered no: a hook
        # seeing `ctx.instance_id is None` could not tell "genuinely
        # unmanaged workspace" from "corrupt ciu.env, swallowed". The warning
        # names the file so the operator can repair it. CIU-80 additionally
        # threads the distinction itself onto HookContext.identity_unreadable
        # (below), rather than only leaving it discoverable in a log line.
        #
        # STDERR, not `warn()` — deliberate, and the reason is a contract, not
        # a style preference. `warn()` prints to STDOUT, and under
        # `ciu check --json` (S13.4a) the versioned JSON document is the only
        # thing this path may put on stdout; a `[WARN]` line ahead of it would
        # break every machine consumer's parse. Same rule `ciu graph
        # --format json` already follows: "diagnostics go to the logger
        # (stderr); only the graph itself goes to stdout". engine.py's twin
        # warning stays on stdout because that path has no machine-readable
        # stdout channel to protect and stdout `[WARN]` is its own idiom.
        print(
            f"[WARN] [S3.12] could not read workspace identity from "
            f"{facts_path}: {exc}. Hook context identity (instance_id, network) "
            "will be None for this check — repair with `ciu env generate`",
            file=sys.stderr,
            flush=True,
        )
        return {}, True


def _resolve_hostdirs_for_render(
    config: dict,
    stack_dir: Path,
    repo_root: Path,
    *,
    physical_root: Path | None = None,
) -> None:
    """Rewrite every ``[<...>.hostdir]`` value to its path string — creating NOTHING.

    Why this exists: the real pipeline rewrites these declarations to absolute
    paths at :func:`engine.create_hostdirs` (Step 8) BEFORE the compose
    template renders at Step 13, so `{{ svc.hostdir.data }}` emits a path.
    ``ciu check`` must not run Step 8 (it creates and chowns directories), but
    skipping the rewrite entirely leaves the raw declaration in the render
    context — an empty string for the auto form, and a Python dict repr for
    the ``{path, uid, mode}`` inline-table form (S6.1), which produces compose
    output that is not even valid YAML. That is a check-time artifact, not a
    defect in the consumer's config, and reporting it as one would make the
    render/consumption stages false-positive on most real stacks.

    Deliberate duplication, named (ciu-P18): engine's resolver
    (``create_hostdirs._resolve_entry`` / ``_scan_section``) is inlined inside
    the function that CREATES, SEEDS and CHOWNS each directory, and
    ``engine.py`` is outside this package's scope, so the pure path half could
    not be extracted for both callers to share. This mirrors that half only:
    same auto-name rule (``vol-<service.name>-<purpose>``), same
    relative-to-stack-dir resolution, same S1.4 physical translation.
    Extracting a shared ``engine.resolve_hostdir_paths`` is filed as
    CIU-QOL-12a alongside the configfile one.

    Shape violations are NOT reported here: an unusable declaration is left
    untouched for the real pipeline's own Step-8 error to name (`ciu check`
    has no S6 stage — hostdir validation is not one of the V8 §2.7 stages).
    """
    from .paths import to_physical_path

    def _physical(path: Path) -> str:
        try:
            return str(to_physical_path(
                path, repo_root=repo_root, physical_root=physical_root
            ))
        except ValueError:
            # No PHYSICAL_REPO_ROOT in scope (S1.4 needs one). The logical path
            # is a faithful-enough bind source for a render that only has to be
            # structurally valid — the check never mounts anything.
            return str(path)

    def _scan(section: dict) -> None:
        hostdir = section.get("hostdir")
        if isinstance(hostdir, dict):
            service_name = section.get("name")
            for purpose, value in list(hostdir.items()):
                if isinstance(value, dict):
                    raw = value.get("path", "")
                elif isinstance(value, str):
                    raw = value
                else:
                    continue
                if raw:
                    path = Path(raw)
                    if not path.is_absolute():
                        path = stack_dir / path
                elif service_name:
                    path = stack_dir / f"vol-{service_name}-{purpose}"
                else:
                    continue
                hostdir[purpose] = _physical(path.resolve())

        for value in section.values():
            if isinstance(value, dict):
                _scan(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        _scan(item)

    _scan(config)


def _check_configfile_declarations(
    stack_dir: Path, root_key: str, merged: dict
) -> list[str]:
    """Stage 6 — S5 configfile declaration shape + file existence. No render.

    Checks, per ``[<root>.<service>.configfile.<name>]`` table: the entry is a
    table; ``template`` is a non-empty string naming a file that EXISTS under
    *stack_dir*; ``target`` is a non-empty ABSOLUTE container path; a declared
    ``schema`` is a non-empty string naming a file that EXISTS; ``instances``,
    when present, is a positive integer. Nothing is rendered, read, or
    written.

    Deliberate duplication, named (ciu-P18): the identical checks already live
    INSIDE :func:`composefile.render_configfiles`, inlined in its per-entry
    ``[S5.1]`` validation block. That function cannot be reused here — it
    renders every template, WRITES each result under ``.ciu/rendered/``
    (creating directories and deleting stale siblings), and requires a
    ``secret_value_fn`` returning real MATERIALIZED secret values. All three
    are exactly what ``ciu check`` must never do (S13.4a / O1), and
    ``composefile.py`` is outside this package's scope, so the shared block
    could not be extracted there into a side-effect-free helper both callers
    share. This walk therefore mirrors that block's existence/shape SUBSET and
    nothing else. Extracting a common
    ``composefile.check_configfile_declarations`` and having BOTH callers use
    it is filed as CIU-QOL-12a.
    """
    findings: list[str] = []
    root = merged.get(root_key)
    if not isinstance(root, dict):
        return findings

    for service_name, service_block in root.items():
        if not isinstance(service_block, dict):
            continue
        configfiles = service_block.get("configfile")
        if not isinstance(configfiles, dict):
            continue
        for cfg_name, cfg in configfiles.items():
            where = f"'{service_name}.{cfg_name}'"
            if not isinstance(cfg, dict):
                findings.append(
                    f"[S5.1] configfile {where} must be a table with "
                    "`template`/`target` keys"
                )
                continue

            template_rel = cfg.get("template")
            if not isinstance(template_rel, str) or not template_rel:
                findings.append(
                    f"[S5.1] configfile {where} is missing a `template` path "
                    "(relative to the stack dir)"
                )
            elif not (stack_dir / template_rel).exists():
                findings.append(
                    f"[S5.1] configfile template not found for {where}: "
                    f"{stack_dir / template_rel}"
                )

            target = cfg.get("target")
            if not isinstance(target, str) or not target:
                findings.append(
                    f"[S5.1] configfile {where} is missing a `target` container path"
                )
            elif not PurePosixPath(target).is_absolute():
                findings.append(
                    f"[S5.1] configfile {where} has a non-absolute `target`: {target!r}"
                )

            schema_rel = cfg.get("schema")
            if schema_rel is not None:
                if not isinstance(schema_rel, str) or not schema_rel:
                    findings.append(
                        f"[S5.1] configfile {where}: `schema` must be a file path "
                        "relative to the stack dir"
                    )
                elif not (stack_dir / schema_rel).exists():
                    findings.append(
                        f"[S5.1] configfile schema file not found for {where}: "
                        f"{stack_dir / schema_rel}"
                    )

            instances_raw = cfg.get("instances")
            if instances_raw is not None and (
                not isinstance(instances_raw, int)
                or isinstance(instances_raw, bool)
                or instances_raw < 1
            ):
                findings.append(
                    f"[S5.1] configfile {where}: 'instances' must be a positive "
                    f"integer, got {instances_raw!r}"
                )

    return findings


def _load_hook_for_check_cached(
    path: Path, cache: dict[Path, tuple[Any, str | None]]
) -> tuple[Any, str | None]:
    """``(callables, error_message)`` for one hook file, imported AT MOST ONCE.

    *cache* is per-``ciu check``-invocation and keyed by the RESOLVED path, so
    a hook file declared at two hook points, or by two different stacks, is
    imported exactly once for the whole run — importing it a second time would
    re-execute the module's import-time code behind the author's back (O3).
    Failures are cached too, so a broken hook is not re-imported per reference
    either.

    A hook module's import-time code can raise ANYTHING, so the catch is
    deliberately broad: an exploding hook file is that hook's own finding, not
    grounds to abort the whole check run.

    Bytecode writing is suppressed for the duration of the import (restored
    afterwards, including on failure). CPython otherwise drops a
    ``__pycache__/`` directory beside every hook file it imports — a real
    write into the consumer's tree, and the one thing that kept `ciu check`
    from being literally side-effect-free (S13.4a / O1). A real `ciu up` still
    caches bytecode as before; only the read-only check declines to.
    """
    if path in cache:
        return cache[path]

    from . import hooks_runner

    saved_dont_write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        entry: tuple[Any, str | None] = (
            hooks_runner.load_hook_for_check(path),
            None,
        )
    except Exception as exc:  # noqa: BLE001 — see docstring
        entry = (None, f"{type(exc).__name__}: {exc}")
    finally:
        sys.dont_write_bytecode = saved_dont_write_bytecode
    cache[path] = entry
    return entry


def _check_required_hooks(
    *,
    rel: str,
    root_key: str,
    merged: dict,
    report: _CheckReport,
) -> None:
    """Stage ``hooks-required`` (S9.1a, CIU-226) — a required hook the MERGED
    config no longer declares.

    The defaults declare ``[<root>.required_hooks].<point>`` = the hook NAMES no
    override may remove. *merged* is read here exactly as the deploy path reads
    it (:func:`engine._hooks_for` / :func:`hooks_runner.run_hooks` take
    ``merged.get(root_key, {}).get("hooks", {}).get(point, [])``), so the check
    and the runtime cannot disagree about which hooks a stack actually has.

    Why this is a whole stage of its own: the requirement is precisely the
    thing the hook would otherwise defend, so the refusal cannot live inside a
    hook's ``validate_config`` — an override that drops the hook drops the
    check with it (the CIU-226 defect). It is a static finding here, so it
    blocks both ``ciu check`` and every ``ciu up`` (S13.4c's automatic preflight).

    Each finding names the HOOK and its POINT, because "required hook missing"
    tells the operator nothing they can act on. A malformed ``required_hooks``
    table is NOT re-reported here: ``validate_required_hooks`` already lands it
    on the ``shape`` stage (one root cause, one finding), and this stage reads
    defensively so a bad declaration can never turn into a traceback.
    """
    root_table = merged.get(root_key)
    if not isinstance(root_table, dict):
        return
    required = root_table.get("required_hooks")
    if not isinstance(required, dict):
        return
    hooks_table = root_table.get("hooks")
    declared_by_point = hooks_table if isinstance(hooks_table, dict) else {}

    for point, names in required.items():
        if not isinstance(names, list):
            continue
        declared = declared_by_point.get(point)
        declared_names = [str(entry) for entry in declared] if isinstance(declared, list) else []
        for name in names:
            if not isinstance(name, str) or not name:
                continue
            if name in declared_names:
                continue
            report.fail(
                "hooks-required",
                f"[S9.1a] required hook {name!r} for point {point!r} is not "
                f"declared in the merged '{root_key}.hooks.{point}' list: the "
                "shipped defaults require it, so an override may append to that "
                "list but must keep this entry (S3.3 replaces a list wholesale, "
                f"so an override that sets '{point}' restates every hook it "
                "keeps). `ciu check` refuses the drop here because the stack's "
                "own validator runs INSIDE that hook",
                stack=rel,
                hook=name,
            )


def _check_hooks_for_stack(
    *,
    rel: str,
    stack_dir: Path,
    repo_root: Path,
    root_key: str,
    merged: dict,
    guarded: dict,
    ciu_context: dict,
    identity: dict,
    identity_unreadable: bool,
    report: _CheckReport,
    cache: dict[Path, tuple[Any, str | None]],
) -> None:
    """Stages 8 + 9 — load every declared hook, then call its optional preflight.

    CIU-226 (``hooks-required``) runs FIRST, on the same merged root table this
    stage reads its hook lists from: a hook the defaults require but the MERGED
    config no longer declares is refused before anything is imported, so an
    override cannot drop the very hook whose ``validate_config`` this stage
    would otherwise run.

    Stage 8 (hooks-load): every path under ``[<root>.hooks].<point>`` is
    resolved against *stack_dir* exactly as :func:`hooks_runner.run_hooks`
    resolves it, then imported ONCE via :func:`_load_hook_for_check_cached`.
    ``load_hook_for_check`` reuses ``load_hook``'s S9.1/S9.2 semantics, so a
    missing file and a module with neither ``run`` nor ``Hook`` are the same
    errors here as during a real ``up`` — they just become findings instead of
    aborting.

    Stage 9 (hooks-preflight): a hook that defines ``validate_config`` (S9.5)
    is called ONCE per stack with the SAME guarded merged config and a
    HookContext as ``run()`` would receive, minus materialized secret paths
    (see :func:`_check_secret_file`). ``run()`` itself is NEVER called.
    ``validate_config`` returns ``list[str]`` — never a bool — and an
    exception escaping its body is reported as THAT hook's own preflight
    failure so one broken hook cannot abort the rest of the run.
    """
    from . import hooks_runner

    # ---- stage `hooks-required` (S9.1a, CIU-226) ----
    _check_required_hooks(rel=rel, root_key=root_key, merged=merged, report=report)

    hooks_table = merged.get(root_key, {}).get("hooks")
    if not isinstance(hooks_table, dict):
        return

    validated: set[Path] = set()
    for point in hooks_runner.HOOK_POINTS:
        declared = hooks_table.get(point)
        if not isinstance(declared, list):
            continue
        for raw in declared:
            path = Path(str(raw))
            if not path.is_absolute():
                path = stack_dir / path
            callables, load_error = _load_hook_for_check_cached(path, cache)
            if load_error is not None:
                report.fail(
                    "hooks-load",
                    f"hook declared at {point} failed to load: {load_error}",
                    stack=rel,
                    hook=str(raw),
                )
                continue
            _run_fn, validate_config = callables
            if validate_config is None:
                report.note(
                    "hooks-preflight",
                    f"{raw}: defines no validate_config — skipped (S9.5, not an error)",
                    stack=rel,
                )
                continue
            if path in validated:
                # Same file declared at more than one point in THIS stack: one
                # config, one verdict — validating twice would only duplicate
                # findings.
                continue
            validated.add(path)

            ctx = hooks_runner.HookContext(
                point=point,
                stack_dir=stack_dir,
                repo_root=repo_root,
                secret_file=_check_secret_file,
                selected_profiles=tuple(ciu_context.get("selected_profiles") or []),
                deployed_stacks=tuple(ciu_context.get("deployed_stacks") or []),
                # CIU-75 renamed the fact keys (the generated table's snake_case
                # names, not `ciu.env`'s SCREAMING_CASE); CIU-80's flag rides
                # alongside them unchanged. Both halves are load-bearing: drop
                # the rename and this reads `None` forever, drop the flag and
                # `identity_unreadable` is permanently False forever.
                instance_id=identity.get("instance_id"),
                network=identity.get("network"),
                identity_unreadable=identity_unreadable,
            )
            try:
                result = validate_config(guarded, ctx)
            except Exception as exc:  # noqa: BLE001 — one hook must not abort the run
                report.fail(
                    "hooks-preflight",
                    f"validate_config raised {type(exc).__name__}: {exc}",
                    stack=rel,
                    hook=str(raw),
                )
                continue

            if result is None:
                report.note(
                    "hooks-preflight",
                    f"{raw}: validate_config returned None — treated as no findings",
                    stack=rel,
                )
                continue
            if isinstance(result, (str, bytes)) or not isinstance(result, (list, tuple)):
                report.fail(
                    "hooks-preflight",
                    f"validate_config returned {type(result).__name__}; S9.5 requires "
                    "a list of findings, each either a message string (ERROR) or a "
                    "(severity, message) pair whose severity is WARN or ERROR "
                    "(empty = OK)",
                    stack=rel,
                    hook=str(raw),
                )
                continue
            for item in result:
                try:
                    severity, message = classify_hook_finding(item)
                except ValueError as exc:
                    report.fail("hooks-preflight", str(exc), stack=rel, hook=str(raw))
                    continue
                if severity == "WARN":
                    report.note(
                        "hooks-preflight", f"[WARN] {message}", stack=rel, hook=str(raw)
                    )
                else:
                    report.fail("hooks-preflight", message, stack=rel, hook=str(raw))


def _check_network_ownership(
    document: object, merged: dict, identity: dict
) -> list[str]:
    """CIU-143 — networks this stack RENDERS under the name CIU already owns.

    ``ciu env generate`` creates the workspace network (S2.8) BEFORE Compose
    runs, and it carries no ``com.docker.compose.network`` label of its own. A
    stack that gives a network the SAME Docker name while declaring it
    ``external: false`` (or omitting ``external`` entirely, which is the same
    ownership claim) asks Compose to own a network it did not create, and
    Compose rejects exactly that at ``docker compose up`` — after the pull. So
    the contradiction is decidable from the rendered document alone: this stage
    reports it, and ``ciu up``'s own ``ciu check`` preflight (S13.4c) refuses
    on it before anything starts.

    The comparison is the network's OWN ``name:``, never its Compose key: an
    entry without ``name`` is created as ``<project>_<key>``, which cannot
    collide with the workspace network. A network declared ``external: true``
    (or ``external:`` with a mapping) is the ACCEPTED shape — CIU declares it,
    Compose never creates it — so it is never flagged, and neither is a
    Compose-owned network under a distinct name.

    The compared name is the one CIU itself guarantees before Compose starts:
    ``deploy.network_name`` when the root declares it, else the generated
    ``network`` fact in the workspace identity — the same
    ``deploy.network_name or facts.get("network")`` precedence
    :func:`ensure_workspace_network` resolves. A root that has neither has
    nothing for Compose to collide with, and the stage says nothing.

    Side-effect-free by construction: the document is already parsed by this
    stage's caller, and nothing here contacts Docker.
    """
    deploy_cfg = merged.get("deploy")
    declared = deploy_cfg.get("network_name") if isinstance(deploy_cfg, dict) else None
    if not isinstance(declared, str) or not declared:
        identity_network = identity.get("network") if isinstance(identity, dict) else None
        declared = identity_network if isinstance(identity_network, str) else None
        source = "this workspace's generated identity network"
    else:
        source = "this root's deploy.network_name"
    if not declared:
        return []
    if not isinstance(document, dict):
        return []
    networks = document.get("networks")
    if not isinstance(networks, dict):
        return []
    findings: list[str] = []
    for key, body in networks.items():
        if isinstance(body, dict) and body.get("external"):
            continue  # declared, not created: the accepted shape (S2.6/S16.9)
        rendered_name = body.get("name") if isinstance(body, dict) else None
        if rendered_name != declared:
            continue
        findings.append(
            f"[CIU-143] Compose network {str(key)!r} renders the Docker name "
            f"{declared!r}, which is {source}, while the stack declares it "
            f"without `external: true`. CIU creates that "
            "network before Compose starts (S2.8) and it carries no "
            "`com.docker.compose.network` label, so Compose would try to own a "
            "network it did not create and reject this stack at "
            "`docker compose up`. Fix either side: declare `external: true` for "
            "the CIU workspace network, or give this Compose-owned network a "
            "different name."
        )
    return findings


def _check_stack_config(
    *,
    rel: str,
    stack_cfg: dict,
    profile: profiles_pkg.Profile,
    repo_root: Path,
    root_key: str,
    ciu_context: dict,
    identity: dict,
    identity_unreadable: bool,
    report: _CheckReport,
    cache: dict[Path, tuple[Any, str | None]],
) -> None:
    """Walk V8 §2.7 stages 2, 3, 5, 6, 8-12 for ONE stack, in memory only,
    plus CIU-226's ``hooks-required`` stage (S9.1a), which walks the same merged
    root table stage 8 reads its hook lists from.

    Stage 7 (registry) is absent here BY SCOPE, not by omission: it is a
    global-config stage that runs once in :func:`action_check` — see the
    marked note where it used to be slated to go.


    Every stage calls the SAME function the real pipeline
    (:func:`engine.main_execution`) delegates to at the corresponding step —
    never a reimplementation — with the sole, documented exception of the
    configfile existence walk (see :func:`_check_configfile_declarations`).

    Nothing here creates a hostdir, materializes a secret, writes a rendered
    compose/overlay/configfile, executes a hook ``run()``, or talks to Docker.
    ``engine.main_execution(dry_run=True)`` is NOT an implementation option:
    it creates no hostdir (CIU-227) but still runs every
    pre_secrets/pre_compose/post_compose hook for real, skipping only
    ``docker compose up`` — the exact behaviour CIU-QOL-12 exists to give
    consumers an alternative to.
    """
    from . import composefile
    from .config_constants import CIU_COMPOSE_TEMPLATE, SHIPPED_COMPOSE

    merged = config_model.deep_merge(profile.config, stack_cfg)
    stack_dir = (repo_root / rel).resolve()
    on_disk = stack_dir.is_dir()

    # ---- stage 3: secrets grammar/placement (engine Step 5's own calls) ----
    # discover() enforces S4 directive grammar + S4.6 name uniqueness;
    # find_misplaced() enforces S4.1/S4.5 placement. Neither materializes.
    specs: list | None = None
    try:
        specs = secret_directives.discover(root_key, merged)
    except ValueError as exc:
        report.fail("secrets", str(exc), stack=rel)
    misplaced = secret_directives.find_misplaced(merged, stack_root_key=root_key)
    if misplaced:
        paths = ", ".join(p for p, _ in misplaced)
        report.fail(
            "secrets",
            f"[S4.5/S4.1] secret directive(s) or secrets table(s) found outside the "
            f"'{root_key}.secrets' scope at: {paths}",
            stack=rel,
        )

    # ---- stage 14: vault-presence (F7, S13.4d, ciu-P46) ----
    # Pure config shape: no I/O, no live probe, no Vault contact — exactly the
    # side-effect-free contract every other stage here carries. `specs` is the
    # SAME discovery the real pipeline's Step 5 performs; when it failed above,
    # this stage has nothing trustworthy to read and stays silent rather than
    # inventing a second finding for one root cause.
    if specs is not None:
        vault_specs = [s for s in specs if s.kind in ("ASK_VAULT", "GEN_TO_VAULT")]
        if vault_specs:
            try:
                vault_addr_from_config(merged)
            except VaultError:
                names = ", ".join(sorted(f"{s.name} ({s.kind})" for s in vault_specs))
                report.fail(
                    "vault-presence",
                    f"[S13.4d] vault directive(s) present ({names} in stack "
                    f"'{rel}') but topology.services.vault is not declared "
                    "(internal_host/internal_port); these secrets could only "
                    "fail at S4.16 runtime, after `ciu up` had started",
                    stack=rel,
                )

    # ---- stage 15: state-secrets (S3.4a, ciu-P46) ----
    # Read off `stack_cfg`, NOT `merged`: `[state]` is a per-stack, top-level
    # table (S3.4) and the global config has none, so merging could only widen
    # the scan to keys this stack does not own and report the same global
    # finding once per selected stack.
    for key_path in config_model.find_secret_shaped_keys(stack_cfg.get("state")):
        report.fail(
            "state-secrets",
            f"[S3.4a] [state].{key_path} is secret-shaped, but `[state]` is an "
            "ordinarily-rendered, ordinarily-readable plaintext table outside "
            "every S4 leak-prevention mechanism (no masking, no post-render "
            "leak scan, no 0440 mode). Persist it with persist:'secret' "
            "(S9.4a) — or, when a directive can express it, declare it in the "
            "stack's secrets table (S4.1)",
            stack=rel,
        )

    # ---- stage 5: governance shape/resolution (engine Step 15's own call) ----
    # Shape and layering only: no cgroup is created, no slice is probed, no
    # systemd is consulted (that is governance_slice_preflight's job, and it
    # is a live-host check, not a config check).
    try:
        governance_mod.resolve_stack_governance(
            merged.get(root_key, {}).get("governance"), profile.config
        )
    except (ValueError, TypeError) as exc:
        report.fail("governance", f"[S15.2] governance shape invalid: {exc}", stack=rel)

    # CIU-215: the opt-in git common-dir table's shape (the engine refuses the
    # same values at render; `ciu check` reports it without rendering).
    try:
        config_model.validate_linked_worktree_table(merged.get(root_key, {}))
    except ValueError as exc:
        report.fail("shape", str(exc), stack=rel)

    # CIU-226: `[<root>.required_hooks]`'s SHAPE, on the same `shape` stage its
    # CIU-215 sibling uses (an engine Step-5 refusal too). Whether a required
    # hook is still DECLARED after the merge is not shape — that is stage
    # `hooks-required`, which reads the merged hook lists below.
    try:
        config_model.validate_required_hooks(merged.get(root_key, {}))
    except ValueError as exc:
        report.fail("shape", str(exc), stack=rel)

    if not on_disk:
        # Every remaining stage reads files under the stack directory. Report
        # that plainly rather than inventing failures for a stack that is not
        # checked out here (mirrors `ciu status`'s "not on disk" row).
        report.note(
            "configfile",
            "stack directory is not present on disk — file-dependent stages skipped",
            stack=rel,
        )
        return

    # ---- stage 6: configfile template/schema existence (S5) ----
    for finding in _check_configfile_declarations(stack_dir, root_key, merged):
        report.fail("configfile", finding, stack=rel)

    # ---- stage 7: registry validation (V8 §2.7) — ciu-P19, NOT here ------
    # ciu-P18 left the insertion point here on the assumption that `[registry]`
    # would be read per-stack out of `merged`. It is not: `registry` is an
    # S3.7 RESERVED GLOBAL namespace, `probe_ref` is handed `profile.config`
    # (never `merged`), and a stack config carrying its own top-level
    # `[registry]` table already fails S3.5 at stage 2 above — it would be a
    # second non-reserved root key. Validating `merged["registry"]` per stack
    # would therefore re-validate the SAME global table N times and emit N
    # copies of every finding. Stage 7 runs ONCE, at global scope, in
    # `action_check`; this comment stays as the pointer.

    if specs is None:
        # Secret discovery failed above, so the S4.21 guard cannot be built
        # reliably. Rendering against an unguarded config could put a raw
        # directive string into the template context, so stop here for this
        # stack; the run is already red (exit 2) from the secrets stage.
        report.note(
            "compose-render",
            "skipped: secret discovery failed for this stack (see the secrets stage)",
            stack=rel,
        )
        return

    # ---- render-context fidelity: engine Steps 7 and 8's PURE halves ----
    # A compose template legitimately reads `auto_generated.*` (Step 7) and
    # `<svc>.hostdir.<purpose>` (rewritten to a path at Step 8). Neither is
    # present in a freshly-merged config, so without these two the render
    # stage would fail on most real stacks for reasons that are artifacts of
    # the check, not defects in the config.
    try:
        engine.auto_generate_values(merged)
    except ValueError as exc:
        # Missing CONTAINER_UID/DOCKER_GID is an S2/ENV bootstrap failure
        # (S10.3 exit 3), already enforced by bootstrap_workspace_env long
        # before this point — re-reporting it here as a config error (exit 2)
        # would file it under the wrong taxonomy. Note it and render without.
        report.note(
            "compose-render",
            f"auto_generated values unavailable ({exc}); template references to "
            "`auto_generated.*` will fail this stack's render",
            stack=rel,
        )
    _resolve_hostdirs_for_render(merged, stack_dir, repo_root)

    # ---- stage 10: compose render, IN MEMORY (S4.21, engine Step 13) ----
    # guard_config replaces every secrets-table entry with a SecretGuard
    # BEFORE the render, which is precisely what makes a template render safe
    # without a single real secret value: a template that tries to stringify
    # one aborts with SecretLeakError instead of leaking it.
    guarded = composefile.guard_config(merged, specs)

    template = stack_dir / CIU_COMPOSE_TEMPLATE
    shipped = stack_dir / SHIPPED_COMPOSE
    if template.is_file():
        try:
            rendered_compose = composefile.render_compose(
                template, guarded, ciu_context=ciu_context
            )
        except Exception as exc:  # noqa: BLE001 — a template can raise anything
            report.fail(
                "compose-render",
                f"{CIU_COMPOSE_TEMPLATE}: {type(exc).__name__}: {exc}",
                stack=rel,
            )
            rendered_compose = None
    elif shipped.is_file():
        rendered_compose = shipped.read_text(encoding="utf-8")
    else:
        rendered_compose = None
        report.note(
            "compose-render",
            f"skipped: neither {CIU_COMPOSE_TEMPLATE} nor {SHIPPED_COMPOSE} is present",
            stack=rel,
        )

    document: object | None = None
    if rendered_compose is not None:
        import yaml

        try:
            document = yaml.safe_load(rendered_compose)
        except yaml.YAMLError:
            # Keep malformed YAML on the established per-stack validation
            # path below. In particular, validate_consumption records it as a
            # finding and continues checking later stacks; image scoping must
            # not turn that report into an early abort.
            pass
        else:
            try:
                rendered_compose = engine.scope_worktree_compose_images(
                    repo_root, rendered_compose, **worktree_pkg.image_scope_kwargs(merged)
                )
            except (RuntimeError, ValueError) as exc:
                report.fail("compose-render", f"[CIU-117] {exc}", stack=rel)
                rendered_compose = None

    # ---- stage 10b: network ownership (CIU-143, S2.8 / S13.4a) ----
    # Decided from the RENDERED document, so the finding names the Docker name
    # the stack actually asks for. `document is None` means unparseable YAML:
    # the consumption stage below reports that, and a second finding for one
    # root cause would bury which one to fix.
    if document is not None:
        for finding in _check_network_ownership(document, merged, identity):
            report.fail("network-ownership", finding, stack=rel)

    # ---- stages 8 + 9: hooks load + validate_config preflight (S9) ----
    _check_hooks_for_stack(
        rel=rel,
        stack_dir=stack_dir,
        repo_root=repo_root,
        root_key=root_key,
        merged=merged,
        guarded=guarded,
        ciu_context=ciu_context,
        identity=identity,
        identity_unreadable=identity_unreadable,
        report=report,
        cache=cache,
    )

    if rendered_compose is None:
        return

    # ---- stage 11: leak scan (S4.22, engine Step 14) ----
    # Called with an EMPTY materialized map because nothing was materialized —
    # which makes this pass structurally vacuous at check time, and saying so
    # is the honest report. The leak barrier that DOES bite here is S4.21's
    # guard inside render_compose above; a template that stringifies a secret
    # already failed the compose-render stage.
    composefile.leak_scan(rendered_compose, {})

    # ---- stage 12: declared-vs-consumed cross-check (S4.20, engine Step 14) ----
    declared_names = {s.name for s in specs}
    hook_consumed = {
        spec.name for spec in specs if getattr(spec, "consumed_by", None) == "hook"
    }
    try:
        unconsumed = composefile.validate_consumption(
            rendered_compose,
            declared_names,
            configfile_mounts=(),
            hook_consumed=hook_consumed,
        )
    except ValueError as exc:
        # A service referencing an UNDECLARED secret is a hard config error in
        # the real pipeline too (this same call raises there) — exit 2.
        report.fail("consumption", str(exc), stack=rel)
        return
    except Exception as exc:  # noqa: BLE001 — see below
        # validate_consumption parses the render with yaml.safe_load, which
        # raises YAMLError (NOT a ValueError) on unparseable output. A compose
        # file docker itself could not parse is a real finding, but it must
        # never escape and abort the whole check run.
        report.fail(
            "consumption",
            f"rendered compose is not parseable YAML: {type(exc).__name__}: {exc}",
            stack=rel,
        )
        return
    for name in unconsumed:
        # WARNING, not a failure — matching engine.py Step 14's own precedent
        # (it prints `[WARN] declared secret ... is consumed by no channel`
        # and keeps going). Two reasons this must not be exit 2 here: making
        # `ciu check` red where `ciu up` is green would make the check
        # unusable as a CI gate, and the check cannot render configfiles, so
        # it cannot see the S5 configfile consumption channel at all and would
        # report false positives for every configfile-consumed secret.
        report.note(
            "consumption",
            f"[S4.20] declared secret '{name}' is consumed by no channel visible to "
            "`ciu check` (configfile consumption is not visible without rendering)",
            stack=rel,
        )


def _check_migration(repo_root: Path, report: _CheckReport) -> None:
    """Run :mod:`ciu.migration_check`'s rule registry as a ``ciu check`` stage.

    GLOBAL scope, exactly once per run: every rule reads the ciu-root, not a
    stack, so running it per stack would emit N identical copies of one finding.

    The registry is walked, never reimplemented — that is the whole reason
    ``ciu migration-check`` was built as a registry rather than as a verb with
    its detection inlined. The ONLY thing this stage adds is the routing of a
    finding's severity into ``ciu check``'s existing aggregation: WARN becomes
    a note (advisory, cannot change the exit code), ERROR becomes a failure
    (exit 2, like every other stage). The standalone verb's "any finding →
    non-zero" rule is deliberately NOT reproduced here: as a stage, a WARN must
    weigh what a WARN weighs everywhere else in this report, or `ciu up`'s
    automatic preflight (S13.4c) would start hard-blocking on advisories.
    """
    from . import migration_check as migration_check_mod

    for finding in migration_check_mod.run_migration_check(repo_root):
        message = (
            f"[{finding.severity}] {finding.rule}: {finding.message} — "
            f"fix: {finding.remediation}"
        )
        if finding.severity == "ERROR":
            report.fail("migration", message)
        else:
            report.note("migration", message)


def _emit_check_report(
    report: _CheckReport,
    *,
    json_output: bool,
    profile_name: str | None,
    live_failed: list[str] | None,
) -> None:
    """Emit the check report — ONE versioned JSON object, or per-stage prose.

    Under ``--json`` the document is the only thing this action writes: a
    single object with ``schema_version``/``operation``/``status``/``profile``
    and ``stages`` in pipeline order, each stage carrying ``status`` plus its
    ``findings`` and ``notes``. When ``--live`` also ran, its verdict is
    attached as a top-level ``live`` key — deliberately NOT a stage, because
    it is the one failure class that maps to exit 1 rather than exit 2 (S13.4).
    """
    if json_output:
        document = report.document(profile_name)
        if live_failed is not None:
            document["live"] = {
                "status": "fail" if live_failed else "pass",
                "unsatisfied": list(live_failed),
            }
        print(json.dumps(document, indent=2))
        return

    for entry in report.stages():
        mark = "x" if entry["status"] == "fail" else "-"
        info(f"  [{mark}] {entry['stage']}: {entry['status']}")
        for note in entry["notes"]:
            where = f"{note['stack']}: " if "stack" in note else ""
            hook = f"[{note['hook']}] " if "hook" in note else ""
            info(f"        note: {where}{hook}{note['message']}")
        for finding in entry["findings"]:
            where = f"{finding['stack']}: " if "stack" in finding else ""
            hook = f"[{finding['hook']}] " if "hook" in finding else ""
            error(f"        {where}{hook}{finding['message']}")


def action_check(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    rendered: dict[str, dict],
    *,
    live: bool = False,
    json_output: bool = False,
) -> int:
    """--check: walk the whole config-validation pipeline (no deploy) — S13.4a.

    Runs, per selected+rendered stack and entirely IN MEMORY, the V8 proposal
    §2.7 stages 1-6 and 8-12: render (already done by the caller), stack shape
    (S3.5/S3.7), secret directive grammar/placement (S4), the provisioning
    graph lint (unchanged from this action's original behaviour), governance
    shape (S15.2), configfile template/schema existence (S5), the
    required-hook lockdown (S9.1a, CIU-226), hook loading
    (S9.1/S9.2), the optional ``validate_config`` hook preflight (S9.5), the
    guarded compose render (S4.21), the leak scan (S4.22), and the
    declared-vs-consumed secret cross-check (S4.20), plus — ONCE per run, at
    global scope — stage 7's `[registry.*]` schema validation (S13.4b) and
    (ciu-P22) stage 13's WARN-only `[service.*]` identity registry
    consistency lint (S3.15, V8-PREP-3 narrowed) — not part of the V8
    proposal's own §2.7 stage numbering, appended after it.

    SIDE-EFFECT-FREE (CIU-QOL-12's whole point): no hostdir is created, no
    secret is materialized, no compose/overlay/configfile is written, no hook
    ``run()`` executes, and Docker is never contacted. That is what makes this
    a usable substitute for `ciu up --dry-run` as a validation tool — the
    dry-run path creates no hostdir (CIU-227) but still runs hooks for real.

    Exit codes are S13.4's, unchanged: ``0`` clean · ``1`` **live probe
    failure only** (``--live``) · ``2`` any static configuration error,
    including every stage added here. ``--live`` is not reached when a static
    stage already failed.

    With *json_output*, the per-stage report is written to stdout as ONE
    versioned JSON object (``schema_version``, ``operation``, ``status``,
    ``profile``, ``stages: [...]`` in pipeline order) and this action prints
    no prose of its own.
    """
    from . import provisioning as provisioning_pkg

    def say(msg: str) -> None:
        if not json_output:
            info(msg)

    def complain(msg: str) -> None:
        if not json_output:
            error(msg)

    say("=" * 60)
    say("CHECK: validating configuration pipeline (S13.4a)")
    say("=" * 60)

    report = _CheckReport()

    # QOL-11: declared layouts/exec-targets/vendor_images are GLOBAL-scope
    # keys (profile.config is the global config, deep-merged with
    # topology_overrides — same accessor used elsewhere in this file, e.g.
    # auto_connect_network). Runs even when `selection` is empty: a malformed
    # globally-declared layout is a real defect regardless of what's selected
    # this run.
    try:
        config_model.validate_declared_features(
            profile.config, hosts_pkg.load_hosts(repo_root)
        )
    except (ValueError, worktree_pkg.WorktreeError) as exc:
        # exec-target shape (S16.7) raises WorktreeError, not ValueError;
        # both are S11 validation-shape failures here, exit 2 either way.
        # This one aborts immediately: it is a GLOBAL-config defect, so every
        # per-stack stage below would be walking a config already known bad.
        report.fail("shape", str(exc))
        complain(str(exc))
        _emit_check_report(
            report,
            json_output=json_output,
            profile_name=profile.name,
            live_failed=None,
        )
        return 2

    # Stage 1 (render) already happened in the caller — `rendered` is its
    # product, and a render failure raised there long before this point.
    report.note("render", f"{len(rendered)} stack config(s) rendered")

    # ---- stage 7: `[registry.*]` schema validation (S13.4b, ciu-P19) ----
    # GLOBAL scope, exactly once per run, for the same reason QOL-11's
    # validate_declared_features above is: `[registry]` is an S3.7 reserved
    # GLOBAL namespace (a stack declaring its own would fail S3.5 at stage 2),
    # `probe_ref` reads it off `profile.config`, and a malformed registry
    # table is a real defect regardless of which stacks this run selected —
    # including when `selection` is empty. Findings therefore carry no
    # `stack` key. `validate_registries` raises nothing: pydantic being
    # absent while a validated table is declared comes back as a finding
    # naming `ciu[registry]`, so it fails LOUDLY at exit 2 instead of being
    # silently skipped, and no other stage is aborted by it.
    # No `complain()` here: `_emit_check_report` prints every finding once at
    # the end, exactly as it does for the other per-stage failures.
    for finding in provisioning_pkg.validate_registries(profile.config, repo_root):
        report.fail("registry", finding)

    # ---- stage 13: `[service.*]` identity registry consistency lint
    # (S3.15, WARN-only, ciu-P22, V8-PREP-3 narrowed) ----
    # Registry-declaration-gated (mirrors S3.14's own opt-in nature): the
    # whole block below is skipped — the lint code path is not entered at
    # all — when `[service.*]` is absent or empty. GLOBAL scope, exactly
    # once per run, same reasoning as stage 7's registry validation just
    # above: `[service.*]` is an S3.7 reserved GLOBAL namespace, read off
    # `profile.config`. Never a refusal: every finding is a `report.note`
    # observation, never `report.fail` — `_CheckReport.failed` inspects
    # only each stage's `status`, which `note()` never touches, so this
    # stage can never flip the run's exit code or make `--live` unreachable.
    # Each message is tagged `[WARN]` so it is recognizable as advisory in
    # both the JSON envelope's `notes` array and the prose "note: " line.
    service_table = profile.config.get("service") or {}
    if service_table:
        deployed_paths = {entry["path"] for entry in selection}
        # location -> declaring stack name, for every entry that HAS a
        # location (CIU/COMPOSE only — EXTERNAL/IN_PROCESS never do, per
        # S3.14, so they never participate in either direction below).
        registered_paths = {
            entry["location"]: stack_name
            for stack_name, entry in service_table.items()
            if isinstance(entry, dict) and isinstance(entry.get("location"), str)
            and entry["location"]
        }
        for location in sorted(registered_paths):
            if location not in deployed_paths:
                report.note(
                    "service-registry",
                    f"[WARN] [service.{registered_paths[location]}] declares "
                    f"location {location!r}, but no currently-selected "
                    "profile/phase deploys it",
                )
        for path in sorted(deployed_paths):
            if path not in registered_paths:
                report.note(
                    "service-registry",
                    f"[WARN] stack {path!r} is deployed but has no "
                    "corresponding [service.*] registry entry",
                )

    # ---- stage 16: `ciu migration-check`'s registry, as a stage (S13.7) ----
    _check_migration(repo_root, report)

    ciu_context = profiles_pkg.render_ciu_context(profile, selection)
    identity, identity_unreadable = _workspace_identity(repo_root)
    hook_cache: dict[Path, tuple[Any, str | None]] = {}

    stacks: dict[str, dict] = {}
    for entry in selection:
        rel = entry["path"]
        if rel not in rendered:
            continue
        stack_cfg = rendered[rel]
        # ---- stage 2: single root key (S3.5) + reserved collisions (S3.7) ----
        try:
            root_key = config_model.validate_stack_shape(stack_cfg)
        except ValueError as exc:
            report.fail("shape", str(exc), stack=rel)
            # No root key ⇒ every later stage is unanchored for this stack.
            continue

        # ---- stage 4: provisioning grammar + graph (unchanged path) ----
        root_section = stack_cfg.get(root_key, {})
        requires = root_section.get("requires", [])
        provides = root_section.get("provides", [])
        if requires or provides:
            # Reject malformed typed refs (spec §2 grammar) before linting.
            try:
                config_model.validate_stack_provisioning(stack_cfg, source=rel)
            except ValueError as exc:
                report.fail("provisioning", str(exc), stack=rel)
            else:
                # CIU-89: `ciu check --live` probes off THIS dict (below), not
                # provisioning_graph() — the override must be threaded through
                # here too, or `--live` alone would still resolve the wrong
                # container even after the fix.
                stacks[rel] = {
                    "requires": requires,
                    "provides": provides,
                    "provides_container": root_section.get("provides_container", {}),
                }

        _check_stack_config(
            rel=rel,
            stack_cfg=stack_cfg,
            profile=profile,
            repo_root=repo_root,
            root_key=root_key,
            ciu_context=ciu_context,
            identity=identity,
            identity_unreadable=identity_unreadable,
            report=report,
            cache=hook_cache,
        )

    if stacks:
        for lint_error in provisioning_pkg.lint_graph(stacks):
            report.fail("provisioning", lint_error)
    else:
        say("No stacks with requires/provides — nothing to check")

    if report.failed:
        _emit_check_report(
            report,
            json_output=json_output,
            profile_name=profile.name,
            live_failed=None,
        )
        complain(f"check failed: {len(report.findings())} finding(s)")
        # S13.4: every static/config-shape failure is exit 2. Exit 1 stays
        # reserved for --live's live PROBE failures below, which are not even
        # attempted when the static config is already red.
        return 2

    all_failed: list[str] | None = None
    if live:
        say("Probing live state...")
        config = profile.config
        all_failed = []
        for entry in selection:
            rel = entry["path"]
            if rel not in stacks:
                continue
            for ref in stacks[rel].get("requires", []):
                # CIU-70: `selection` here is the FULL selection, so `stacks`
                # is already the whole run's graph — the provider of every ref
                # is in it, and it is what the probe resolves its container
                # from instead of a literal `postgres`/`minio` service key.
                result = provisioning_pkg.probe_ref(
                    ref, config, repo_root, stacks=stacks
                )
                if result.satisfied:
                    say(f"  OK  {ref}")
                else:
                    complain(f"  FAIL {ref}: {result.reason}")
                    all_failed.append(ref)

    _emit_check_report(
        report,
        json_output=json_output,
        profile_name=profile.name,
        live_failed=all_failed,
    )

    if all_failed:
        complain(f"Live probe failed: {len(all_failed)} unsatisfied requirement(s)")
        return 1
    if live:
        say("Live probe passed")

    if not json_output:
        success("check passed")
    return 0


def check_preflight(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    rendered: dict[str, dict],
    *,
    skip_check: bool = False,
) -> None:
    """Run ``ciu check``'s static checks before ``ciu up`` starts anything (CIU-64).

    ``ciu check`` is documented as genuinely side-effect-free — no hostdir is
    created, no secret materialized, no hook ``run()`` executed, Docker never
    contacted — which is exactly what makes it safe to run unconditionally as
    a preflight. Before CIU-64 it ran ONLY on the explicit ``ciu check`` verb,
    so an operator who deployed straight from ``ciu up`` got no benefit from
    either the graph lint or any hook's ``validate_config``: the "relies on
    someone remembering" shape this tool's own validation machinery exists to
    eliminate everywhere else.

    Only ERROR-severity findings refuse. WARN-severity findings (S9.5,
    CIU-65) are printed by :func:`_emit_check_report` as ``note: [WARN] …``
    lines and deliberately do NOT block — a two-tier vocabulary whose lower
    tier still blocks is a one-tier vocabulary.

    Modelled on the ``[S7.x]`` provisioning-graph refusal this sits beside:
    raises ``ValueError``, which :func:`engine._exit_code_for` maps to exit 2
    (S10.3 configuration/validation). ``--skip-check`` is the break-glass
    escape, mirroring ``--no-preflight``'s existing precedent for the live
    per-stack requires probe — and it ANNOUNCES itself, because a silently
    skipped gate is a gate that is not there.
    """
    if skip_check:
        warn(
            "--skip-check: skipping the `ciu check` static preflight (S13.4a, "
            "break-glass) — a configuration error it would have refused now "
            "surfaces mid-deploy, after stacks have already started"
        )
        return
    info("Preflight: running `ciu check`'s static validation (S13.4a, CIU-64)")
    rc = action_check(repo_root, profile, selection, rendered, live=False, json_output=False)
    if rc != 0:
        raise ValueError(
            "[S13.4a] `ciu check` found ERROR-severity finding(s) — refusing to "
            "deploy before anything starts. The findings are printed above. Fix "
            "them, or re-run with --skip-check to deploy anyway (break-glass). "
            "WARN-severity findings never reach this refusal."
        )


def action_graph(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    rendered: dict[str, dict],
    *,
    fmt: str = "mermaid",
) -> int:
    """--graph: render the requires/provides dependency graph (no deploy).

    Writes Mermaid (default), Graphviz DOT, or JSON to STDOUT (so it can be piped
    into docs); diagnostics go to the logger (stderr).
    """
    from . import provisioning as provisioning_pkg

    def _diag(prefix: str, msg: str) -> None:
        # CIU-86: stdout carries only the graph (S13.5); notices and errors
        # go to stderr for every format.
        print(f"[{prefix}] {msg}", file=sys.stderr, flush=True)

    stacks: dict[str, dict] = {}
    for entry in selection:
        rel = entry["path"]
        if rel not in rendered:
            continue
        stack_cfg = rendered[rel]
        try:
            root_key = config_model.validate_stack_shape(stack_cfg)
        except ValueError as exc:
            _diag("ERROR", str(exc))
            return 2
        root_section = stack_cfg.get(root_key, {})
        requires = root_section.get("requires", [])
        provides = root_section.get("provides", [])
        if not (requires or provides):
            continue
        # ``--graph`` is an inspection action, but it must not turn malformed
        # provisioning declarations into a plausible-looking topology.  Keep
        # its input contract identical to ``--check`` and the deploy preflight:
        # an invalid typed ref is configuration failure (exit 2), not a graph
        # edge to an invented/unprovided target.
        try:
            config_model.validate_stack_provisioning(stack_cfg, source=rel)
        except ValueError as exc:
            _diag("ERROR", str(exc))
            return 2
        # NOTE: deliberately NOT threading `provides_container` (CIU-89) into
        # this dict — unlike provisioning_graph()/action_check()'s own
        # `stacks` dicts, THIS one is echoed verbatim into `--graph --fmt
        # json`'s public "stacks" key (render_graph()); `--graph` never
        # resolves a probe container, so there is nothing here for
        # provides_container to affect, and adding it would be an unasked-for
        # shape change to an external tooling contract.
        stacks[rel] = {"requires": requires, "provides": provides}

    if not stacks:
        _diag("INFO", "No stacks with requires/provides — nothing to graph")
        return 0

    print(provisioning_pkg.render_graph(stacks, fmt=fmt))
    return 0


@dataclass(frozen=True)
class _CleanOwner:
    """Who a ``clean`` acts for (CIU-191): this checkout's own generated identity.

    ``instance_id``/``repo_root`` come from the checkout's own
    ``[ciu.instance.generated]`` facts, never from the ambient environment.
    ``is_instance`` marks an S16 worktree instance, whose unlabelled
    name-prefix matches cannot be attributed and are therefore left alone.
    """

    instance_id: Optional[str]
    repo_root: Optional[str]
    is_instance: bool
    # A worktree instance whose facts were READ but carry no instance id: its
    # shared-tag objects cannot be attributed, so a tagged clean refuses.
    unattributable: bool = False


_NO_LABEL = ("", "<no value>")


def _clean_owner(repo_root: Path) -> Optional[_CleanOwner]:
    """The owner identity for *repo_root*, or None when it has none to prove.

    None (no facts, not a worktree instance) keeps the pre-CIU-191 behaviour:
    nothing can be attributed, so nothing is filtered.
    """
    from .workspace_env import WorkspaceEnvError, read_generated_facts

    is_instance = _is_worktree_instance(repo_root)
    readable = True
    try:
        facts = read_generated_facts(repo_root, allow_repair=False)
    except WorkspaceEnvError:
        facts, readable = {}, False
    instance_id = facts.get("instance_id") or None
    physical = facts.get("physical_repo_root") or None
    if instance_id is None and not is_instance:
        return None
    return _CleanOwner(
        instance_id=instance_id,
        repo_root=os.path.normpath(physical) if physical else None,
        is_instance=is_instance,
        # A never-generated checkout (no facts file) owns nothing, so the
        # strict filter removes nothing and the clean proceeds; only a facts
        # file that exists yet records no id is refused.
        unattributable=(
            is_instance and readable and instance_id is None
            and generated_facts_path(repo_root).exists()
        ),
    )


def _owner_verdict(owner: _CleanOwner, instance_label: str, root_label: str) -> Optional[str]:
    """None when the object is this owner's to remove, else the skip reason.

    A name prefix (``{project}-{env}-``) or a compose project name is shared by
    every checkout whose deploy tags are not per-instance (CIU-104): the
    ownership labels are the only proof. A different ``ciu.instance`` or
    ``ciu.repo-root`` is foreign; no label is unattributable, which a worktree
    instance leaves alone (the main checkout predates the labels and keeps
    removing its own legacy objects).
    """
    instance = instance_label.strip()
    root = root_label.strip()
    if instance in _NO_LABEL:
        if owner.is_instance:
            return "unlabelled (cannot be attributed to this worktree instance)"
        return None
    if owner.instance_id is None or instance != owner.instance_id:
        return f"owned by another instance ({instance})"
    if root not in _NO_LABEL and owner.repo_root and os.path.normpath(root) != owner.repo_root:
        return f"owned by another checkout ({root})"
    return None


def _owned_names(
    kind_args: list[str],
    owner: _CleanOwner,
    skipped: list[tuple[str, str]],
    *,
    what: str,
    name_ok: Callable[[str], bool] = lambda _name: True,
) -> list[str]:
    """Run a ``docker <kind> ls/ps`` listing with ownership labels and filter it."""
    result = procutil.docker(kind_args, capture=True, check=False)
    if result.returncode != 0:
        raise ValueError(f"[S6.4a] {what} failed: {(result.stderr or '').strip()}")
    kept: list[str] = []
    for line in (result.stdout or "").splitlines():
        fields = line.split("\t")
        name = fields[0].strip()
        if not name or not name_ok(name):
            continue
        reason = _owner_verdict(
            owner,
            fields[1] if len(fields) > 1 else "",
            fields[2] if len(fields) > 2 else "",
        )
        if reason is None:
            kept.append(name)
        else:
            skipped.append((name, reason))
    return kept


_OWNER_LABEL_FORMAT = '{{.Names}}\t{{.Label "ciu.instance"}}\t{{.Label "ciu.repo-root"}}'
_OWNER_LABEL_FORMAT_VOLUME = '{{.Name}}\t{{.Label "ciu.instance"}}\t{{.Label "ciu.repo-root"}}'


def _matching_containers(
    config: dict,
    *,
    all_states: bool = False,
    owner: Optional[_CleanOwner] = None,
    skipped: Optional[list[tuple[str, str]]] = None,
    strict: bool = False,
) -> list[str]:
    """Return containers whose name matches ``^{project}-{env}-`` (S7.8).

    Uses ``docker ps --filter name=`` (substring) then re-filters in Python with
    an anchored regex, so unrelated projects sharing a substring are excluded.

    With ``all_states=True`` the listing adds ``-a`` so **exited** containers are
    included — required for teardown (``clean``), where an exited one-shot
    init/sidecar (``*-vault-init``, ``Exited (0)``) is invisible to a plain
    ``docker ps`` yet still pins the project's named volumes (CIU-3, S6.4).
    Callers that only want running containers (``--stop``) keep the default.

    With *owner* (CIU-191, ``clean``) a prefix match is only a candidate: the
    ownership labels must also prove it belongs to *owner*, because the prefix
    is shared by every checkout that does not use a per-instance
    ``environment_tag``. Non-owned candidates are appended to *skipped* as
    ``(name, reason)`` and never returned.

    *strict* (CIU-193, ``down``): a failed unfiltered listing raises
    ValueError instead of warning and returning ``[]``, so "could not list"
    never reads as "nothing running". The owner-filtered listing always
    raises.
    """
    deploy_cfg = config.get("deploy", {})
    project = deploy_cfg.get("project_name")
    env_tag = deploy_cfg.get("environment_tag")
    if not project or not env_tag:
        raise ValueError("[ERROR] deploy.project_name/environment_tag not set in config")
    prefix = f"{project}-{env_tag}-"
    anchored = re.compile(rf"^{re.escape(prefix)}")
    cmd = ["ps"]
    if all_states:
        cmd.append("-a")
    fmt = "{{.Names}}" if owner is None else _OWNER_LABEL_FORMAT
    cmd += ["--filter", f"name={prefix}", "--format", fmt]
    try:
        if owner is not None:
            return _owned_names(
                cmd, owner, skipped if skipped is not None else [],
                what="docker ps", name_ok=lambda n: bool(anchored.match(n)),
            )
        result = procutil.docker(cmd, check=False)
    except FileNotFoundError as exc:
        raise ValueError(f"[ERROR] docker not available: {exc}") from exc
    if result.returncode != 0:
        if strict:
            raise ValueError(f"docker ps failed: {(result.stderr or '').strip()}")
        warn(f"docker ps failed: {result.stderr}")
        return []
    return [
        n.strip()
        for n in (result.stdout or "").splitlines()
        if n.strip() and anchored.match(n.strip())
    ]


def _refuse_if_protected(config: dict, args: argparse.Namespace, action_label: str) -> Optional[int]:
    """CIU-105 — refuse ``--stop``/``--clean`` against a ``[deploy] protected
    = true`` instance unless ``--i-understand-this-is-protected`` is ALSO
    given.

    Ownership (whose checkout this even is) is a separate question this does
    not answer — see the still-unbuilt v8 ``owner_id`` design
    (``KNOWN_ISSUES_TODO_BACKLOG.md`` CIU-105). This guards the RIGHTFUL
    owner's own accidental teardown instead: the "wrong tab, forgot which
    checkout" slip that ordinary ``-y`` does nothing to prevent, because
    verified by reading source (not assumed) the ONLY ``input()``-gated
    confirmation anywhere in this CLI today is ``ciu secrets reset``
    (``engine.py``) — ``--stop``/``--clean`` have never had one.

    Reads ``[deploy].protected`` from *config* — the caller's own current
    rendered tree, not a label stamped on the live container at deploy time
    (CIU-105's proposed-fix point 3, deliberately deferred: closing THAT gap
    needs a deploy-time label-stamping mechanism this checkout does not have
    yet). This closes the common, high-frequency case (an operator standing
    in the SAME checkout that declares itself protected) with zero new
    infrastructure; it does not defend against a protected instance whose
    local config was separately edited back to unprotected after deploy.

    Returns 1 (having already printed the refusal) when protected and not
    overridden; ``None`` when the caller should proceed exactly as before —
    every non-protected instance's teardown is completely unchanged.
    """
    deploy_cfg = config.get("deploy", {})
    if not isinstance(deploy_cfg, dict) or not deploy_cfg.get("protected"):
        return None
    if getattr(args, "i_understand_this_is_protected", False):
        return None
    error(
        f"[CIU-105] refusing --{action_label}: this instance is marked "
        f"[deploy] protected = true. Pass --i-understand-this-is-protected "
        f"to proceed."
    )
    return 1


def _stop_owner(repo_root: Path, config: dict) -> Optional[_CleanOwner]:
    """The ownership filter a ``down`` applies (CIU-193), or None for none.

    Only a TAGGED config can share its name prefix and compose project names
    with other checkouts; untagged projects are identity-derived (CIU-46) and
    already per-instance. A tag that looks per-instance (``"$INSTANCE_ID"``)
    is still filtered: a local value match proves nothing about the tags
    another checkout chose (review round 2). A worktree instance whose facts
    record no instance id cannot attribute anything, so it raises
    RuntimeError instead of guessing.
    """
    deploy_cfg = config.get("deploy", {})
    if not (deploy_cfg.get("project_name") and deploy_cfg.get("environment_tag")):
        return None
    owner = _clean_owner(repo_root)
    if owner is not None and owner.unattributable:
        raise RuntimeError(
            f"[CIU-193] {repo_root} is a managed worktree but records no instance id, "
            "so the containers that share its deploy tags cannot be attributed to it; "
            "refusing to stop anything. Run `ciu env generate` in that worktree first."
        )
    return owner


def _report_stop_skips(skipped: list[tuple[str, str]]) -> None:
    """Name every candidate a ``down`` leaves running, with the reason."""
    if not skipped:
        return
    unique = sorted(set(skipped))
    info(f"Leaving {len(unique)} container(s) running that this checkout does not own:")
    for name, reason in unique:
        info(f"  NOT stopping {name}: {reason}")
    if any(reason.startswith("unlabelled") for _name, reason in unique):
        info(
            "  Unlabelled containers carry no CIU ownership labels (started before "
            "S16.9, from a checkout without a CIU worktree record, or a shipped "
            "stack), so a worktree cannot prove they are its own; if one is, stop "
            "it by name with `docker stop <name>`."
        )


def action_stop(
    config: dict,
    *,
    repo_root: Optional[Path] = None,
    selection: Optional[list[dict]] = None,
) -> int:
    """--stop: stop project containers (volumes preserved) — S7.8 / B4.

    Bare (``selection`` None): anchored prefix match via ``docker ps --filter
    name=`` + a Python regex re-filter, then ONE batched ``docker stop c1 c2
    ...``. No infra_containers NameError (the v1 B4 path is gone).

    Restricted (CIU-146; ``selection`` given because ``--profile`` or
    ``--phases`` was passed): stops ONLY the containers, running or exited,
    of the selected stacks, enumerated by the exact
    ``com.docker.compose.project`` label of each stack's resolved compose
    project. An empty selection refuses (returns 1) rather than falling back
    to the whole project: a narrowed teardown never silently widens.

    Ownership (CIU-193): with a *repo_root* and a tagged config, both forms
    stop only the candidates whose ``ciu.instance``/``ciu.repo-root`` labels
    prove they belong to this checkout (:func:`_owner_verdict`, the CIU-191
    rule ``clean`` uses); every other candidate is printed with the reason and
    left running. Leaving foreign containers alone is not a failure (rc 0).
    """
    info("=" * 60)
    info("STOP: stopping project containers (volumes preserved)")
    info("=" * 60)
    # CIU-193: with shared (non per-instance) deploy tags the name prefix and
    # the tagged compose project name select EVERY checkout's containers, so a
    # candidate must also prove ownership by label, exactly as ``clean`` does
    # (CIU-191). No repo root (direct library callers) keeps the old behaviour.
    try:
        owner = _stop_owner(repo_root, config) if repo_root is not None else None
    except RuntimeError as exc:
        error(str(exc))
        return 1
    skipped: list[tuple[str, str]] = []
    if selection is not None:
        if repo_root is None:
            error("[CIU-146] restricted --stop needs the repo root; refusing to widen to the whole project")
            return 1
        if not selection:
            error(
                "[CIU-146] --profile/--phases selected no stacks; refusing to "
                "stop anything (a restricted --stop never widens to the whole project)"
            )
            return 1
        try:
            projects = _stack_compose_projects(repo_root, config, selection)
            containers = _stack_project_containers(
                projects, owner=owner, skipped=skipped,
            )
        except ValueError as exc:
            error(f"[CIU-146] cannot resolve the selected stacks' containers: {exc}")
            return 1
    else:
        try:
            containers = _matching_containers(
                config, owner=owner, skipped=skipped, strict=True,
            )
        except ValueError as exc:
            error(f"[CIU-193] cannot list this checkout's containers: {exc}")
            return 1
    _report_stop_skips(skipped)
    if not containers:
        info("No matching containers running")
        return 0
    info(f"Stopping {len(containers)} container(s): {', '.join(containers)}")
    try:
        result = procutil.docker(["stop", *containers], check=False)
    except FileNotFoundError as exc:
        error(f"docker not available: {exc}")
        return 1
    if result.returncode != 0:
        error(f"docker stop failed: {result.stderr}")
        return 1
    success(f"stopped {len(containers)} container(s)")
    return 0


def _workspace_identity_network(repo_root: Path) -> str:
    """Read the instance ``network`` from THIS workspace's own generated facts.

    The generated ``[ciu.instance.generated]`` facts file (S3.1b/S3.1c) is
    the authority for the workspace's network name since CIU-75 — never the
    legacy ``ciu.env`` export, and never the ambient process environment,
    which a shell that sourced a different checkout's ciu.env may carry
    (CIU-41). Empty when no generated table exists or it names no network.

    CIU-62 — the semantics decision, not a token widening. Two conditions used
    to collapse into the same ``""``: "this checkout has no generated record"
    (legitimate: `ciu env generate` was never run here) and "the record exists
    but CIU could not parse it". Only the first is genuinely *no network*; the
    second is INDETERMINATE, and folding it into ``""`` is the estate's
    absence-for-emptiness anti-pattern with a live consequence — an instance
    clean would silently skip removing its own identity network and still
    announce the S6.4a zero-objects invariant as satisfied, because a network
    that was never resolved is never enumerated as a survivor either. So a
    PRESENT but unreadable facts file raises: ``OSError`` (read), a non-UTF-8
    byte (``UnicodeDecodeError``) and a malformed table (all normalized to
    ``WorkspaceEnvError`` by the reader) become one ``ValueError``, which
    :func:`action_clean` reports and fails the clean on — the same treatment
    its sibling volume/network/container enumerations already give
    indeterminacy. An ABSENT generated table still returns ``""``, unchanged.
    """
    facts_path = generated_facts_path(repo_root)
    try:
        values = read_generated_facts(repo_root)
    except WorkspaceEnvError as exc:
        raise ValueError(
            f"could not read the workspace identity network from "
            f"{facts_path}: {exc}"
        ) from exc
    return values.get("network", "")


def _is_worktree_instance(repo_root: Path) -> bool:
    """True when THIS checkout carries an S16 worktree-instance lifecycle record.

    The record is the instance/main discriminator for cleanup semantics
    (S6.4a): an instance is ephemeral and must tear down completely; the main
    workspace may deliberately keep its own network (devcontainer residence)
    but must then SAY so.
    """
    if (repo_root / worktree_pkg.WORKTREE_INSTANCE_RECORD).is_file():
        return True
    # CIU-191: the record is written per CIU root, and a multi-root checkout's
    # sibling root may not carry one. A LINKED git worktree is never the main
    # checkout, so it takes the strict (instance) ownership rule either way.
    return _is_linked_git_worktree(repo_root)


def _stack_compose_project(repo_root: Path, config: dict, stack_dir: Path) -> str:
    """Compose project name (S8.7) for ONE stack directory that exists on disk.

    The single-stack primitive behind :func:`_stack_compose_projects` (S6.4a
    enumeration) and ``action_status`` (CIU-QOL-6): both need the SAME
    tags-present/tags-absent branching, at per-entry granularity, and must
    never drift out of sync with each other — this is the one place the
    branch is written.

    CIU-46: when ``deploy.project_name``/``environment_tag`` are absent,
    shipped mode still deploys under the WORKSPACE-IDENTITY compose project
    derived from THIS checkout's generated identity facts (the basename
    fallback is withdrawn) — ``engine.identity_compose_project_name`` (raises
    when they are missing or key-less: a project that cannot be named refuses,
    never guesses). Tags present keeps the S8.7 scoped name via
    ``engine.compose_project_name``, unchanged.
    """
    deploy_cfg = config.get("deploy", {})
    if not deploy_cfg.get("project_name") or not deploy_cfg.get("environment_tag"):
        return engine.identity_compose_project_name(repo_root, stack_dir)
    return engine.compose_project_name(config, stack_dir)


def _stack_compose_projects(repo_root: Path, config: dict, selection: list[dict]) -> list[str]:
    """Compose project names (S8.7) of the selected stacks that exist on disk.

    Covers shipped stacks too: their compose runs create ``*_default``
    networks and label their volumes with the same project name.

    CIU-46 cutover: when ``deploy.project_name``/``environment_tag`` are
    absent, shipped mode still deploys — under the WORKSPACE-IDENTITY compose
    project derived from THIS checkout's generated identity facts (S8.7; the
    basename fallback
    is withdrawn). Returning ``[]`` here (the pre-CIU-46 behavior) made every
    S6.4a enumeration pass skip those stacks entirely, so their
    ``*_default`` networks and label-prefixed volumes survived a reported-
    clean teardown. Tags absent → each existing selected stack contributes
    its identity-derived name, computed by the SAME
    ``engine.identity_compose_project_name`` up passed as ``-p`` (a missing
    or key-less overlay raises — a teardown that cannot be named refuses,
    never skips); tags present keeps the S8.7 scoped names, unchanged.

    Per-entry resolution is delegated to :func:`_stack_compose_project` so
    this enumeration and ``action_status`` can never disagree about what a
    given stack's project name is.
    """
    projects: list[str] = []
    seen: set[str] = set()
    for entry in selection:
        stack_dir = (repo_root / entry["path"]).resolve()
        if not stack_dir.is_dir():
            continue
        project = _stack_compose_project(repo_root, config, stack_dir)
        if project not in seen:
            seen.add(project)
            projects.append(project)
    return projects


# Plain top-level int, matching every other machine document in this codebase
# (worktree.py's WORKTREE_JSON_SCHEMA_VERSION/BRANCHES_SCHEMA_VERSION, this
# module's own ProvenanceResult.schema_version) — not a new numbering scheme.
STATUS_SCHEMA_VERSION = 1


def action_status(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    *,
    json_output: bool,
) -> int:
    """--status: read-only per-stack container health/image report (CIU-QOL-6).

    For every selected stack: resolve its compose project exactly like
    :func:`_stack_compose_projects` does (:func:`_stack_compose_project`,
    same per-entry branching, never reimplemented here), then inspect its
    containers via ``diagnose._inspect`` (already a project-scoped Docker
    inspect — no second docker ps/inspect round trip) and classify each
    container's health via ``health_pkg.classify``.

    A stack directory missing on disk gets a row with ``compose_project:
    None`` and empty ``containers`` — never silently dropped. A compose
    project that DOES exist but currently has zero containers is a
    legitimate empty ``containers: []`` (stack not started, not an error);
    the two cases are distinguished structurally by whether
    ``compose_project`` is ``None`` (missing on disk) or a resolved string
    (exists, nothing running).

    A ``RuntimeError`` from ``diagnose._inspect`` (Docker daemon unreachable,
    per its own docstring) is deliberately NOT caught here — it propagates to
    the CLI verb's top-level handler, which turns it into a clear `[ERROR]`
    message and a non-zero exit. Catching and reporting it as an empty result
    would collapse "Docker itself is unreachable" into "nothing running" —
    the exact "absence for emptiness" anti-pattern this package's review
    focus calls out; those are different determinations and must never look
    the same on stdout.
    """
    config = profile.config
    stacks: list[dict] = []
    for entry in selection:
        stack_dir = (repo_root / entry["path"]).resolve()
        row: dict[str, Any] = {
            "path": entry["path"],
            "name": entry["name"],
            "phase_key": entry["phase_key"],
            "compose_project": None,
            "containers": [],
        }
        if stack_dir.is_dir():
            project = _stack_compose_project(repo_root, config, stack_dir)
            row["compose_project"] = project
            containers = []
            for item in diagnose._inspect(project):
                containers.append({
                    "name": item["Name"].lstrip("/"),
                    "status": health_pkg.classify(item.get("State")),
                    "image": item.get("Config", {}).get("Image"),
                })
            row["containers"] = containers
        stacks.append(row)

    document = {
        "schema_version": STATUS_SCHEMA_VERSION,
        "profile": profile.name,
        "stacks": stacks,
    }

    if json_output:
        print(json.dumps(document, indent=2))
        return 0

    for row in stacks:
        project_display = row["compose_project"] if row["compose_project"] is not None else "(not on disk)"
        containers_display = " ".join(
            f"{c['name']}={c['status']}" for c in row["containers"]
        ) if row["containers"] else "(no containers)"
        info(f"{row['name']}  {project_display}  {containers_display}")
    return 0


def _teardown_containers(
    config: dict,
    stack_projects: list[str],
    *,
    tagged: bool,
    name_owner: Optional[_CleanOwner],
    stack_scoped: bool,
    skipped: Optional[list[tuple[str, str]]] = None,
) -> list[str]:
    """The containers ONE teardown pass may remove, enumerated exactly.

    CIU-242 (R4): a full clean starts from the S7.8 ``{project}-{env}-*`` name
    prefix when the deploy tags are set (S6.4). That is correct for a
    selection-wide clean and WRONG for ``clean --dir``: the prefix is shared by
    every stack of this checkout, so a scoped clean would reach a sibling's
    containers. With *stack_scoped* the pass is the exact compose-project
    enumeration — the CIU-46 path a tags-absent selection already takes — and
    CIU-193 ownership filtering still applies through *name_owner*, because a
    tagged compose project name is shared by every checkout with the same deploy
    tags (R2: widening what is selectable never widens what may be removed).

    Raises ValueError on daemon failure: indeterminate never folds into
    "nothing to remove" (review B3).
    """
    if tagged and not stack_scoped:
        return _matching_containers(
            config, all_states=True, owner=name_owner, skipped=skipped,
        )
    return _stack_project_containers(
        stack_projects, owner=name_owner, skipped=skipped,
    )


def _stack_project_containers(
    stack_projects: list[str],
    *,
    owner: Optional[_CleanOwner] = None,
    skipped: Optional[list[tuple[str, str]]] = None,
) -> list[str]:
    """Containers of the given S8.7 projects via the compose project label.

    CIU-46: the S7.8 name-prefix pass (``^{project}-{env_tag}-``) cannot see
    a tags-absent shipped stack's containers — compose names them after the
    workspace-identity project, not the instance prefix. The compose
    project label is an exact per-project enumeration, all states (an exited
    one-shot init must be removed or it pins the project's volumes, CIU-3).

    Raises ValueError on daemon failure — indeterminate never folds into
    "nothing to remove" (review B3).

    With *owner* (CIU-193, a restricted ``down``) a tagged compose project is
    shared by every checkout with the same deploy tags, so each listed
    container must also prove ownership by label; the others go to *skipped*.
    """
    found: list[str] = []
    for project in stack_projects:
        if owner is not None:
            found.extend(_owned_names(
                [
                    "ps", "-a",
                    "--filter", f"label=com.docker.compose.project={project}",
                    "--format", _OWNER_LABEL_FORMAT,
                ],
                owner, skipped if skipped is not None else [],
                what=f"docker ps for compose project {project!r}",
            ))
            continue
        result = procutil.docker(
            [
                "ps", "-a",
                "--filter", f"label=com.docker.compose.project={project}",
                "--format", "{{.Names}}",
            ],
            capture=True,
            check=False,
        )
        if result.returncode != 0:
            raise ValueError(
                f"[S6.4a] docker ps failed for compose project {project!r}: "
                f"{(result.stderr or '').strip()}"
            )
        found.extend(
            n.strip() for n in (result.stdout or "").splitlines() if n.strip()
        )
    return sorted(set(found))


def _network_endpoints(network: str) -> Optional[list[dict]]:
    """Endpoint containers attached to *network*; None when it does not exist.

    A failed inspect must NOT read as "no endpoints" (absence-for-emptiness):
    the None return lets callers distinguish a gone network from an
    unresolvable one.
    """
    inspect = procutil.docker(["network", "inspect", network], capture=True, check=False)
    if inspect.returncode != 0:
        return None
    try:
        data = json.loads(inspect.stdout)
    except json.JSONDecodeError:
        raise ValueError(
            f"[S6.4a] docker network inspect {network!r} returned unparsable output; "
            "cannot determine attached endpoints"
        )
    if not isinstance(data, list) or not data:
        return []
    containers = data[0].get("Containers") or {}
    endpoints = []
    for container_id, info in containers.items():
        endpoints.append({"id": container_id, "name": info.get("Name", container_id)})
    return endpoints


def _endpoint_foreign_reason(name: str, owner: _CleanOwner) -> Optional[str]:
    """None when the attached container *name* is *owner*'s, else why it is not.

    An endpoint that cannot be inspected is not provably the owner's, so it
    counts as foreign (fail closed).
    """
    result = procutil.docker(
        ["inspect", "--format",
         '{{index .Config.Labels "ciu.instance"}}\t{{index .Config.Labels "ciu.repo-root"}}',
         name],
        capture=True, check=False,
    )
    if result.returncode != 0:
        return "could not be inspected"
    fields = (result.stdout or "").rstrip("\n").split("\t")
    return _owner_verdict(
        owner, fields[0], fields[1] if len(fields) > 1 else "",
    )


def _network_foreign_reason(network: str, owner: _CleanOwner) -> Optional[str]:
    """None when *network*'s own ownership labels name *owner*, else why not.

    Compose also stamps ``com.docker.compose.project`` on a network, but that
    is shared by every checkout with the same deploy tags and is NOT ownership
    proof. A network that cannot be inspected is not provably the owner's.
    """
    inspect = procutil.docker(["network", "inspect", network], capture=True, check=False)
    if inspect.returncode != 0:
        return "could not be inspected"
    try:
        data = json.loads(inspect.stdout)
        labels = (data[0].get("Labels") or {}) if isinstance(data, list) and data else {}
    except (json.JSONDecodeError, AttributeError):
        return "could not be inspected"
    return _owner_verdict(
        owner, str(labels.get("ciu.instance", "")), str(labels.get("ciu.repo-root", "")),
    )


def _split_foreign_endpoint_networks(
    networks: list[str],
    owner: Optional[_CleanOwner],
    *,
    removing: frozenset[str] = frozenset(),
    exempt: str = "",
) -> tuple[list[str], list[tuple[str, str]]]:
    """Partition *networks* into removable and kept-for-a-foreign-endpoint.

    CIU-191 / F1: ``_remove_identity_networks`` disconnects every lingering
    endpoint before removing a network, which is only correct when the endpoint
    is this owner's own. A network with an endpoint that is neither in
    *removing* (containers this same clean is removing) nor provably *owner*'s
    belongs to someone else and is KEPT, never disconnected, and a network
    whose own ownership labels are not the owner's is kept regardless of
    endpoints. *exempt* (the
    checkout's own identity network) is always removable.
    """
    if owner is None:
        return list(networks), []
    removable: list[str] = []
    kept: list[tuple[str, str]] = []
    for net in networks:
        if net == exempt:
            # The instance-unique identity network is this checkout's by name;
            # a devcontainer attached to it is detached by design (CIU-43).
            removable.append(net)
            continue
        # CIU-191: the network's OWN labels decide first; a stopped foreign
        # stack leaves its network with no running endpoint to betray it.
        own_reason = _network_foreign_reason(net, owner)
        if own_reason is not None:
            kept.append((net, f"not this checkout's network: {own_reason}"))
            continue
        try:
            endpoints = _network_endpoints(net)
        except ValueError as exc:
            kept.append((net, f"endpoints could not be read: {exc}"))
            continue
        foreign = [
            e["name"] for e in endpoints or []
            if e["name"] not in removing and _endpoint_foreign_reason(e["name"], owner)
        ]
        if foreign:
            kept.append((net, f"still has foreign endpoint(s): {', '.join(sorted(foreign))}"))
        else:
            removable.append(net)
    return removable, kept


def _network_exists(network: str) -> bool:
    """STATE-based network existence via an exact-name ``network ls`` filter.

    Unlike ``inspect`` (whose non-zero exit is ambiguous between "absent" and
    "daemon unreachable"), ``ls --filter name=^<net>$`` exits 0 with empty
    output for an absent network while the daemon is up. A non-zero exit here
    is therefore ALWAYS a daemon/binary failure and raises — callers must
    treat that as INDETERMINATE (fail closed), never as "gone" (review B3).
    """
    result = procutil.docker(
        ["network", "ls", "--filter", f"name=^{network}$",
         "--format", "{{.Name}}"],
        capture=True,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError(
            f"[S6.4a] docker network ls failed for {network!r} "
            f"(daemon failure?): {(result.stderr or '').strip()}"
        )
    return any(
        line.strip() == network for line in (result.stdout or "").splitlines()
    )


def _workspace_network_attached(network: str) -> bool:
    """True when the workspace network still has an attached endpoint (CIU-171).

    Indeterminate state (daemon or parse failure) counts as attached: the keep
    is the safe side, removal never happens on a guess.
    """
    try:
        endpoints = _network_endpoints(network)
    except ValueError as exc:
        warn(f"workspace network endpoint check failed for {network!r}: {exc}")
        return True
    return bool(endpoints)


_STACK_MARKERS = (
    "ciu.toml.j2", "ciu.toml", "docker-compose.yml", "docker-compose.yml.j2",
    "docker-compose.yaml", "compose.yml", "compose.yaml",
)
_STACK_SCAN_SKIP = frozenset({"node_modules", "__pycache__"})


def _known_stack_projects(repo_root: Path, config: dict) -> list[str]:
    """Exact S8.7 compose project names of EVERY stack directory under *repo_root*.

    The tagged network sweep (CIU-171) must find the networks of a stack that was
    deployed outside the profile selection (``up --dir``, a pushed bundle) without
    ever matching on a name prefix: ``dstdns-prod-`` is also the prefix of the env
    tag ``prod-x``'s projects. A project belongs to THIS bundle only when it is
    ``{project}-{env}-{stack dir basename}`` of a stack directory that exists here.
    Hidden directories, ``vol-*`` data directories and ``node_modules`` are not scanned.
    """
    deploy_cfg = config.get("deploy", {})
    if not deploy_cfg.get("project_name") or not deploy_cfg.get("environment_tag"):
        return []
    names: set[str] = set()
    for current, dirs, files in os.walk(repo_root):
        dirs[:] = [
            d for d in dirs
            if not d.startswith(".") and not d.startswith("vol-") and d not in _STACK_SCAN_SKIP
        ]
        if Path(current) != Path(repo_root) and any(m in files for m in _STACK_MARKERS):
            names.add(engine.compose_project_name(config, Path(current)))
    return sorted(names)


def _tagged_project_networks(
    repo_root: Path, config: dict, known_projects: list[str],
) -> tuple[list[str], list[tuple[str, str]]]:
    """Networks of this bundle's stacks outside the selection (S7.8, CIU-171).

    Matches the compose project LABEL VALUE exactly against the stack directories
    found on disk (:func:`_known_stack_projects`), never a name prefix, and never
    disconnects anything: a network that still has an attached endpoint after the
    project's containers were removed belongs to someone else (a shared network,
    another environment's stack, the devcontainer) and is returned as *kept*
    ``(name, reason)`` instead. Raises ``ValueError`` on a daemon failure.
    """
    candidates = [p for p in _known_stack_projects(repo_root, config) if p not in known_projects]
    removable: list[str] = []
    kept: list[tuple[str, str]] = []
    for net in _list_stack_project_networks(candidates):
        try:
            endpoints = _network_endpoints(net)
        except ValueError as exc:
            kept.append((net, f"endpoints could not be read: {exc}"))
            continue
        if endpoints:
            names = ", ".join(sorted(e["name"] for e in endpoints))
            kept.append((net, f"still has foreign endpoint(s): {names}"))
            continue
        removable.append(net)
    return removable, kept


def _list_stack_project_networks(stack_projects: list[str]) -> list[str]:
    """Networks compose created for the given S8.7 projects (label filter).

    Exact per-project enumeration — covers ``<project>_default`` AND stacks
    declaring custom-named compose networks; never a broad glob (review N1).
    Raises on daemon failure (fail closed).
    """
    found: list[str] = []
    for project in stack_projects:
        result = procutil.docker(
            [
                "network", "ls",
                "--filter", f"label=com.docker.compose.project={project}",
                "--format", "{{.Name}}",
            ],
            capture=True,
            check=False,
        )
        if result.returncode != 0:
            raise ValueError(
                f"[S6.4a] docker network ls failed for compose project "
                f"{project!r}: {(result.stderr or '').strip()}"
            )
        found.extend(
            v.strip() for v in (result.stdout or "").splitlines() if v.strip()
        )
    return sorted(set(found))


def _remove_identity_networks(
    networks: list[str],
) -> tuple[list[str], list[tuple[str, str]]]:
    """Disconnect lingering endpoints then remove each named network.

    Returns ``(removed, blocked)`` where *blocked* pairs each surviving
    network with the reason (a disconnect failure names the endpoint).
    Networks already absent are silently fine. Removal never silently keeps:
    anything not removed comes back as *blocked* and fails clean (S6.4a).
    """
    removed: list[str] = []
    blocked: list[tuple[str, str]] = []
    for network in networks:
        try:
            if not _network_exists(network):
                continue  # already gone (state-verified)
            endpoints = _network_endpoints(network)
        except ValueError as exc:
            blocked.append((network, str(exc)))
            continue
        if endpoints is None:
            # existed moments ago, gone now — a concurrent teardown won; fine.
            continue
        failed_disconnect = False
        for endpoint in endpoints:
            name = endpoint["name"]
            res = procutil.docker(["network", "disconnect", network, name], check=False)
            if res.returncode != 0:
                warn(f"docker network disconnect failed for {name!r}: {res.stderr}")
                blocked.append((network, f"endpoint {name!r} could not be disconnected"))
                failed_disconnect = True
        if failed_disconnect:
            continue
        rm = procutil.docker(["network", "rm", network], check=False)
        # Re-check from Docker STATE: a zero exit can race a concurrent
        # connect, and a non-zero rm exit may still mean "gone". An ls FAILURE
        # here is indeterminate — blocked, never folded into success (B3).
        try:
            still_there = _network_exists(network)
        except ValueError as exc:
            blocked.append((network, f"could not verify removal: {exc}"))
            continue
        if still_there:
            detail = (rm.stderr or "").strip().splitlines()[-1] if (rm.stderr or "").strip() else "removal refused"
            blocked.append((network, detail))
            continue
        removed.append(network)
    return removed, blocked


def action_clean_identity(
    repo_root: Path,
    instance_id: str,
    *,
    yes: bool = False,
    expected_checkout: str | Path | None = None,
) -> int:
    """Remove Docker resources carrying one retired CIU identity.

    This intentionally bypasses normal config/bootstrap loading: the normal
    reader refuses the very old identity this command exists to retire. V7
    Compose labels are the authority for stack resources; the identity
    network name is read from the old generated record when available, with
    the top-level deterministic spelling as the no-record case.
    """
    if not re.fullmatch(r"[a-z0-9]{6}", instance_id):
        error("--identity must be a six-character lower-case base36 instance id")
        return 2
    repo_name = repo_root.name.lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", repo_name):
        error(f"cannot derive a safe CIU resource prefix from repo name {repo_name!r}")
        return 2

    if not yes:
        try:
            answer = input(
                f"Remove Docker resources labelled for {repo_name}/{instance_id} "
                f"from {repo_root}? [y/N] "
            ).strip().lower()
        except EOFError:
            answer = ""
        if answer not in ("y", "yes"):
            info("clean identity cancelled")
            return 0

    from .workspace_env import (
        WorkspaceEnvError,
        _detect_physical_repo_root,
        _identity_labeled_resources,
        generated_facts_path,
        outdated_generated_identity,
        read_generated_facts,
    )

    network_names = {f"{repo_name}-{instance_id}-network"}
    requested_checkout: str | None = None
    if expected_checkout is not None:
        requested_checkout = os.path.normpath(os.fspath(expected_checkout))
        if not os.path.isabs(requested_checkout):
            error("--expected-checkout must be an absolute CIU root path")
            return 2
        try:
            current = read_generated_facts(repo_root, allow_repair=False)
        except WorkspaceEnvError as exc:
            error(
                f"cannot verify the primary CIU identity in {repo_root}; "
                f"refusing expected-checkout cleanup: {exc}"
            )
            return 1
        primary_id = current.get("instance_id")
        primary_checkout_physical = current.get("physical_repo_root")
        if not primary_id or not primary_checkout_physical:
            error(
                f"cannot verify the primary CIU identity in {repo_root}; "
                "refusing expected-checkout cleanup"
            )
            return 1
        if instance_id == primary_id:
            error(
                f"refusing to clean identity {instance_id}: it is the primary "
                f"checkout's current identity at {primary_checkout_physical}"
            )
            return 1
        if requested_checkout == os.path.normpath(primary_checkout_physical):
            error(
                f"refusing to clean identity {instance_id}: expected checkout "
                "is the primary CIU root"
            )
            return 1

    old_checkout: str | None = None
    try:
        outdated = outdated_generated_identity(repo_root)
    except WorkspaceEnvError as exc:
        # A corrupt file does not stop label cleanup. The requested identity
        # is explicit and each Docker target below is independently selected
        # by its exact Compose project label.
        warn(f"could not read {generated_facts_path(repo_root)}: {exc}")
        outdated = None
    if outdated and outdated.get("instance_id") == instance_id:
        network_names.add(outdated.get("network", ""))
        old_checkout = outdated.get("physical_repo_root") or None
    network_names.discard("")

    if requested_checkout is not None:
        expected_checkout = requested_checkout
    elif old_checkout is not None:
        expected_checkout = old_checkout
    else:
        try:
            current = read_generated_facts(repo_root, allow_repair=False)
        except WorkspaceEnvError:
            current = {}
        expected_checkout = current.get("physical_repo_root") or None
    if expected_checkout is None:
        try:
            expected_checkout = str(_detect_physical_repo_root(repo_root))
        except (OSError, WorkspaceEnvError):
            expected_checkout = None

    try:
        from .workspace_env import _identity_project_labels
        labelled = _identity_labeled_resources(
            instance_id, expected_checkout=expected_checkout
        )
        projects = _identity_project_labels(
            instance_id, repo_name, expected_checkout=expected_checkout
        )
    except WorkspaceEnvError as exc:
        error(str(exc))
        return 1

    failures: list[str] = []
    removed: list[str] = []
    # The CIU ownership pair is the strongest v7 witness. Remove only objects
    # bearing the exact id and checkout labels; a project label found on one
    # such object is not by itself permission to delete every sibling object
    # with that project name.
    for kind in ("container", "volume", "network"):
        resources = labelled[kind]
        if not resources:
            continue
        command = {
            "container": ["rm", "-f", *resources],
            "volume": ["volume", "rm", *resources],
            "network": ["network", "rm", *resources],
        }[kind]
        try:
            result = procutil.docker(command, capture=True, check=False)
        except (FileNotFoundError, OSError) as exc:
            failures.append(f"could not remove labelled {kind}s: {exc}")
            continue
        if result.returncode != 0:
            failures.append(
                f"could not remove labelled {kind}s: "
                f"{(result.stderr or result.stdout or '').strip()}"
            )
        else:
            removed.extend(f"{kind}:{name}" for name in resources)

    # Pre-S16.9 v7 resources have no `ciu.instance` label. Their generated
    # Compose project contains the exact repo/id prefix, so it is safe to
    # enumerate the complete old project by Compose's exact project label.
    legacy_prefix = f"{repo_name}-{instance_id}-"
    legacy_projects = sorted(
        project for project in projects if project.startswith(legacy_prefix)
    )
    for project in legacy_projects:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", project):
            failures.append(f"refusing malformed Compose project label {project!r}")
            continue
        for kind, args in (
            ("container", ["ps", "-aq", "--filter", f"label=com.docker.compose.project={project}"]),
            ("volume", ["volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"]),
            ("network", ["network", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"]),
        ):
            try:
                listed = procutil.docker(args, capture=True, check=False)
            except (FileNotFoundError, OSError) as exc:
                failures.append(f"could not list {kind}s for {project!r}: {exc}")
                continue
            if listed.returncode != 0:
                failures.append(
                    f"could not list {kind}s for {project!r}: "
                    f"{(listed.stderr or listed.stdout or '').strip()}"
                )
                continue
            resources = [line.strip() for line in (listed.stdout or "").splitlines() if line.strip()]
            if not resources:
                continue
            verb = {"container": "rm", "volume": "volume rm", "network": "network rm"}[kind]
            argv = verb.split() + ( ["-f"] if kind == "container" else [] ) + resources
            try:
                result = procutil.docker(argv, capture=True, check=False)
            except (FileNotFoundError, OSError) as exc:
                failures.append(f"could not remove {kind}s for {project!r}: {exc}")
                continue
            if result.returncode != 0:
                failures.append(
                    f"could not remove {kind}s for {project!r}: "
                    f"{(result.stderr or result.stdout or '').strip()}"
                )
            else:
                removed.extend(f"{kind}:{name}" for name in resources)

    # CIU's workspace network is created outside Compose and has no Compose
    # label, so its exact name comes from the old file (or the same-root
    # derivation) and is removed separately after labelled containers.
    try:
        listed_networks = procutil.docker(
            ["network", "ls", "--format", "{{.Name}}"], capture=True, check=False
        )
    except (FileNotFoundError, OSError) as exc:
        failures.append(f"could not list Docker networks: {exc}")
    else:
        if listed_networks.returncode != 0:
            failures.append(
                "could not list Docker networks: "
                f"{(listed_networks.stderr or listed_networks.stdout or '').strip()}"
            )
        else:
            existing = {line.strip() for line in (listed_networks.stdout or "").splitlines()}
            for network in sorted(existing & network_names):
                result = procutil.docker(["network", "rm", network], capture=True, check=False)
                if result.returncode != 0:
                    failures.append(
                        f"could not remove network {network!r}: "
                        f"{(result.stderr or result.stdout or '').strip()}"
                    )
                else:
                    removed.append(f"network:{network}")

    if failures:
        for detail in failures:
            error(detail)
        return 1
    success(
        f"cleaned identity {instance_id}: "
        + (", ".join(removed) if removed else "no labelled resources found")
    )
    return 0


# S6.4b (CIU-60) — the workspace-level files `ciu clean --vanilla`
# additionally removes. Every one of them is gitignored and regenerable:
# `ciu.global.toml` by any render, `ciu.env` and `ciu.instance.generated.toml`
# by `ciu env generate`, and `ciu.global.instance.toml.j2` by the worktree
# lifecycle writer (its HAND-authored content, if any, is not regenerable —
# which is exactly why plain `clean` must never touch it and `--vanilla` must
# be explicit).
#
# ciu-P47 added the fourth entry rather than leaving it out: the generated
# facts file is now a separate artifact of the same `ciu env generate` that
# writes `ciu.env`, so a `--vanilla` that removed one and kept the other would
# leave the workspace in a state neither "freshly cloned" nor generated.
VANILLA_RESET_FILES: tuple[str, ...] = (
    GLOBAL_CONFIG_RENDERED,
    WORKSPACE_ENV,
    GLOBAL_CONFIG_INSTANCE_OVERRIDES,
    INSTANCE_GENERATED_FACTS,
)


def _remove_vanilla_reset_files(repo_root: Path) -> int:
    """S6.4b — remove :data:`VANILLA_RESET_FILES` under *repo_root*.

    An absent file is a silent no-op for that file (a `--vanilla` over an
    already-clean workspace succeeds); an OSError removing a present one is an
    error, because a `--vanilla` that leaves one standing did not do what it
    said. Returns the rc contribution (0 or 1).
    """
    rc = 0
    removed: list[str] = []
    for name in VANILLA_RESET_FILES:
        target = repo_root / name
        try:
            target.unlink()
        except FileNotFoundError:
            continue
        except OSError as exc:
            error(f"--vanilla: could not remove {target}: {exc}")
            rc = 1
            continue
        removed.append(name)
    if removed:
        info(f"--vanilla: removed {', '.join(removed)}")
    else:
        info("--vanilla: nothing to remove (workspace already at vanilla state)")
    return rc


def _clean_network_targets(
    repo_root: Path,
    config: dict,
    stack_projects: list[str],
    *,
    tagged: bool,
    stack_scoped: bool = False,
) -> tuple[list[str], dict[str, str], list[str], str]:
    """The identity-scoped networks a clean targets (S6.4a / CIU-43 / CIU-171).

    Returns ``(targets, keeps, errors, identity_network)``: *keeps* maps a network to why it is
    deliberately left, *errors* are indeterminate enumerations that must fail
    the clean. Shared by the real clean and the ``--dry-run`` plan so the two
    can never disagree about what is targeted.
    """
    errors: list[str] = []
    is_instance = _is_worktree_instance(repo_root)
    try:
        identity_network = _workspace_identity_network(repo_root)
    except ValueError as exc:
        # CIU-62: a PRESENT but unparseable facts file leaves the identity
        # network indeterminate. Never fold that into "there is no identity
        # network" — that would skip its removal AND skip it from the S6.4a
        # survivor check, reporting a complete clean over a surviving network.
        errors.append(f"workspace identity network unresolvable (S6.4a): {exc}")
        identity_network = ""
    keep_networks: dict[str, str] = {}
    if stack_scoped:
        # CIU-242 (R4): the workspace identity network belongs to the CHECKOUT,
        # not to one stack — the siblings a scoped clean leaves standing are
        # still attached to it, so it is kept and named.
        if identity_network:
            keep_networks[identity_network] = (
                "workspace network of this checkout (a scoped clean leaves the "
                "other stacks alone)"
            )
    elif identity_network and not is_instance:
        # CIU-171: the main workspace keeps its network only while something (the
        # devcontainer) is actually attached to it; a standalone or pushed bundle
        # has no residence to keep it for.
        if _workspace_network_attached(identity_network):
            keep_networks[identity_network] = (
                "workspace network of the main workspace (devcontainer residence)"
            )
        else:
            info(f"workspace network {identity_network} has no attached devcontainer; removing it")
    target_networks: list[str] = []
    if identity_network and identity_network not in keep_networks:
        target_networks.append(identity_network)
    try:
        # Exact per-project enumeration (S6.4a): compose-labeled networks of
        # the selected stacks — <project>_default AND custom-named ones. A
        # daemon failure here is indeterminate and fails the clean (B3).
        for net in _list_stack_project_networks(stack_projects):
            if net not in target_networks and net not in keep_networks:
                target_networks.append(net)
        # CIU-171: a stack deployed outside the profile selection (`up --dir`, a
        # pushed bundle) owns compose networks the selection never names; the
        # tagged S7.8 prefix finds them the same way it finds its containers.
        # A SCOPED clean must not sweep them: those networks belong to the
        # stacks it is deliberately leaving alone (CIU-242, R4).
        if tagged and not stack_scoped:
            sweep, sweep_kept = _tagged_project_networks(repo_root, config, stack_projects)
            for net in sweep:
                if net not in target_networks and net not in keep_networks:
                    target_networks.append(net)
            for net, reason in sweep_kept:
                if net not in target_networks and net not in keep_networks:
                    keep_networks[net] = reason
    except ValueError as exc:
        errors.append(str(exc))
    return target_networks, keep_networks, errors, identity_network


def _print_clean_plan(
    repo_root: Path,
    config: dict,
    stack_projects: list[str],
    *,
    tagged: bool,
    owner: Optional[_CleanOwner],
    name_owner: Optional[_CleanOwner],
    stack_scoped: bool = False,
) -> int:
    """Print what ``clean`` will remove and what it will leave (CIU-191).

    Read-only. Names every container, volume and network by the same filters
    the destructive passes use, plus the candidates skipped as not this
    checkout's (with the reason). Returns 1 when an enumeration was
    indeterminate (the plan is then incomplete), else 0.
    """
    rc = 0
    skipped: list[tuple[str, str]] = []
    info(f"Clean plan for {repo_root}:")
    if owner is None:
        info("  identity: (none recorded; no ownership filter)")
    else:
        info(
            f"  identity: instance {owner.instance_id or '(unknown)'}, "
            f"root {owner.repo_root or '(unknown)'}"
        )
    try:
        containers = _teardown_containers(
            config, stack_projects,
            tagged=tagged, name_owner=name_owner, stack_scoped=stack_scoped,
            skipped=skipped,
        )
    except ValueError as exc:
        error(f"plan: container enumeration failed: {exc}")
        containers, rc = [], 1
    try:
        volumes = _project_volumes_to_remove(
            config, stack_projects=stack_projects, owner=name_owner, skipped=skipped,
            name_pass=not stack_scoped,
        )
    except ValueError as exc:
        error(f"plan: volume enumeration failed: {exc}")
        volumes, rc = [], 1
    targets, keeps, errors, identity_network = _clean_network_targets(
        repo_root, config, stack_projects, tagged=tagged, stack_scoped=stack_scoped,
    )
    for message in errors:
        error(f"plan: {message}")
        rc = 1
    targets, foreign_kept = _split_foreign_endpoint_networks(
        targets, owner, removing=frozenset(containers), exempt=identity_network,
    )
    for net, reason in foreign_kept:
        keeps.setdefault(net, reason)
    info(f"  containers to remove ({len(containers)}): {', '.join(containers) or '-'}")
    info(f"  volumes to remove ({len(volumes)}): {', '.join(volumes) or '-'}")
    info(f"  networks to remove ({len(targets)}): {', '.join(targets) or '-'}")
    for name, reason in sorted(set(skipped)):
        info(f"  NOT touching {name}: {reason}")
    for net, reason in keeps.items():
        info(f"  NOT touching network {net}: {reason}")
    return rc


def _root_has_cleanable_stack(repo_root: Path) -> bool:
    """Whether this CIU root owns a native or shipped stack to clean.

    A global defaults marker defines a CIU root, while a stack defaults marker
    defines a native stack. Nested CIU roots are separate owners and are not
    counted here; worktree removal discovers and cleans each one separately.
    The shipped compose filename is included because shipped stacks do not
    have a CIU stack defaults template.
    """
    root = Path(repo_root).resolve()
    ignored_directories = {
        ".assay", ".git", ".run-gate", ".worktrees", "__pycache__",
        "artifacts", "node_modules",
    }

    def raise_walk_error(exc: OSError) -> None:
        raise exc

    for current, directories, files in os.walk(
        root, topdown=True, onerror=raise_walk_error, followlinks=False,
    ):
        current_path = Path(current)
        if current_path != root and GLOBAL_CONFIG_DEFAULTS in files:
            directories[:] = []
            continue
        if STACK_CONFIG_DEFAULTS in files or SHIPPED_COMPOSE in files:
            return True
        directories[:] = [
            name for name in directories
            if name not in ignored_directories
            and not name.startswith("vol-")
            and not (current_path / name).is_symlink()
        ]
    return False


def _clean_global_only_root(
    repo_root: Path,
    config: dict,
    *,
    vanilla: bool,
    plan_only: bool,
) -> int:
    """``ciu clean`` for a global-only CIU root (CIU-202).

    Such a root owns no stack, so the container, volume and per-stack reset
    passes have nothing to do and plain ``clean`` is a successful no-op. The
    workspace-level state is still this root's, though: ``--vanilla`` is a
    reset to freshly-cloned state and must still remove
    :data:`VANILLA_RESET_FILES`, and since ``ciu.instance.generated.toml`` is
    the only record naming the workspace identity network, that network is
    removed first (same instance-vs-main keep rule as a full clean), and the
    files are only removed when the network removal succeeded.
    """
    if not vanilla:
        info("global-only root: nothing to clean")
        return 0
    info("global-only root: no stacks to clean")
    targets, keeps, errors, _identity = _clean_network_targets(
        repo_root, config, [], tagged=False,
    )
    if plan_only:
        info(f"  networks to remove ({len(targets)}): {', '.join(targets) or '-'}")
        for net, reason in keeps.items():
            info(f"  NOT touching network {net}: {reason}")
        present = [name for name in VANILLA_RESET_FILES if (repo_root / name).exists()]
        info(f"  --vanilla would remove: {', '.join(present) or '-'}")
        for message in errors:
            error(f"plan: {message}")
        return 1 if errors else 0
    rc = 0
    for message in errors:
        error(message)
        rc = 1
    removed, blocked = _remove_identity_networks(targets)
    if removed:
        info(f"Removed {len(removed)} network(s): {', '.join(removed)}")
    for net, reason in keeps.items():
        try:
            if _network_exists(net):
                info(f"kept: {net} ({reason})")
        except ValueError as exc:
            warn(f"kept-network check failed for {net!r}: {exc}")
    for net in targets:
        try:
            still_there = _network_exists(net)
        except ValueError as exc:
            error(
                f"post-clean invariant unverifiable (S6.4a): network {net!r} "
                f"could not be checked — {exc}"
            )
            rc = 1
            continue
        if still_there:
            reason = next((r for n, r in blocked if n == net), "survived removal")
            error(f"post-clean invariant violated (S6.4a): network {net!r} remains — {reason}")
            rc = 1
    if rc == 0:
        rc = _remove_vanilla_reset_files(repo_root) or rc
    else:
        warn(
            "--vanilla skipped: the teardown above did not complete, so "
            f"{', '.join(VANILLA_RESET_FILES)} are kept for the retry"
        )
    if rc == 0:
        success("clean complete")
    else:
        error("clean completed with errors")
    return rc


def clean_stack(
    repo_root: Path,
    selector: str,
    *,
    profiles: list[str] | None = None,
    ignore_errors: bool = False,
    protected_ack: bool = False,
    dry_run: bool = False,
) -> int:
    """``ciu clean --dir PATH``: reset exactly ONE explicitly named stack.

    CIU-242 (R4): the post-condition is a single-stack reset — that stack's
    containers, volumes, ``vol-*`` hostdirs and rendered artifacts are removed
    exactly as a full clean would remove them, and its SIBLINGS keep their
    containers and volumes, so a second ``up --dir`` of the same stack starts
    from scratch while the sibling keeps running.

    The selection is :func:`single_stack_selection` — the same one-entry
    selection ``down --dir`` stops and ``status --dir`` reports — and every
    destructive pass is told it is scoped (:func:`action_clean`'s
    ``stack_scoped``), because two of them are selection-sweeping by design and
    would otherwise reach the siblings.
    """
    repo_root = Path(repo_root).resolve()
    relative_stack = _explicit_stack_relative(repo_root, selector)
    global_config = load_global_config(repo_root)
    profile = resolve_profiles(global_config, profiles)
    selection = single_stack_selection(repo_root, relative_stack, profile)
    if not dry_run:
        # CIU-105, the same gate the project-wide form applies. A `--dry-run`
        # removes nothing, so the protected-instance refusal has nothing to guard
        # (the same rule `--clean --dry-run` already follows).
        refusal = _refuse_if_protected(
            profile.config,
            argparse.Namespace(i_understand_this_is_protected=protected_ack),
            "clean",
        )
        if refusal is not None:
            return refusal
    return action_clean(
        repo_root, profile, selection,
        ignore_errors=ignore_errors,
        plan_only=dry_run,
        stack_scoped=True,
    )


def action_clean(
    repo_root: Path,
    profile: profiles_pkg.Profile,
    selection: list[dict],
    *,
    ignore_errors: bool,
    vanilla: bool = False,
    plan_only: bool = False,
    stack_scoped: bool = False,
) -> int:
    """--clean: stop+remove containers, remove project volumes + networks, reset.

    *stack_scoped* (CIU-242, R4) is ``ciu clean --dir``: the SELECTION is one
    explicitly named stack, so every pass must stay inside it. That is more than
    a smaller ``selection`` list, because two of the passes are selection-SWEEPING
    by design — the S7.8 ``{project}-{env}-*`` name prefix (containers, step 1;
    volumes, step 3) and the CIU-171 tagged network sweep both reach every stack
    of THIS checkout. A scoped clean replaces them with the exact compose-project
    passes for the one stack, keeps the workspace identity network (siblings are
    still attached to it), and leaves the workspace lease and the CIU-205
    selection record alone — both describe the whole checkout, not one stack.

    Lean reimplementation of v1 cleanup (S6.4 semantics, COMPOSE_PROFILES='*'
    for down-with-profiles instead of v1's hardcoded 'full,pgadmin'):
      1. stop + remove project containers — the anchored S7.8 name-prefix pass
         when the deploy tags are set; when absent, the compose-label pass per
         selected stack's legacy project (CIU-46: a tags-absent shipped stack
         runs under the workspace-identity project, invisible to the
         name prefix);
      2. per-stack engine.reset_service (down -v via overlay + vol-*/rendered
         cleanup, B14 stack-dir scoped);
      3. remove project volumes — the ``{project}-{env}-*`` name pass (S6.4)
         plus a compose-label pass per selected stack's compose project
         (CIU-43: catches named volumes like ``<project>-vault-data`` that
         carry the bare project prefix, second reproduction on 6.3.0; CIU-46:
         the project list includes legacy names when the tags are absent);
      4. remove identity-scoped networks (S6.4a, CIU-43): the workspace
         identity network (from THIS workspace's own ciu.env) and each
         selected stack's ``<compose-project>_default``. Lingering endpoints
         are disconnected first; an endpoint that cannot be disconnected is
         named and fails the clean — never silently kept.
         Instance-vs-main split: an S16 worktree instance (lifecycle record
         present) removes ALL of its identity-scoped networks unconditionally;
         the MAIN workspace deliberately keeps its own workspace network (the
         devcontainer stays attached to it) but names the keep in its output.
    The post-clean invariant covers containers, volumes AND networks: any
    survivor that was not a declared keep makes clean exit 1, so a false
    "clean complete" over surviving identity-scoped objects is impossible.

    *vanilla* (S6.4b / CIU-60) is purely ADDITIVE: with it False — the default,
    and what every existing caller gets — this function's behaviour is
    unchanged, and in particular every :data:`VANILLA_RESET_FILES` entry
    (`ciu.global.toml`, `ciu.env`, `ciu.global.instance.toml.j2` and
    `ciu.instance.generated.toml`) is left exactly where it is, as they always
    have been (S3.1b even makes preservation of the last two a REQUIREMENT of
    plain clean). With it True, they are additionally removed after everything
    above, for a full reset to freshly-cloned state — but only when everything
    above SUCCEEDED. A clean that failed leaves them in place:
    `ciu.instance.generated.toml` carries the workspace identity the retry
    needs (and `ciu.env` its legacy export), and deleting them over a
    half-torn-down workspace would take away the very record naming what is
    still standing.
    """
    root_path = Path(repo_root).resolve()
    if (
        not stack_scoped
        and (root_path / GLOBAL_CONFIG_DEFAULTS).is_file()
        and not _root_has_cleanable_stack(root_path)
    ):
        return _clean_global_only_root(
            root_path, profile.config, vanilla=vanilla, plan_only=plan_only,
        )

    info("=" * 60)
    info("CLEAN: removing containers, volumes, and rendered artifacts")
    info("=" * 60)
    config = profile.config
    rc = 0

    # CIU-46: resolve the selected stacks' compose projects ONCE — S8.7 scoped
    # names when the deploy tags are set, workspace-identity names derived
    # from THIS checkout's generated identity facts when absent (a tagless shipped stack runs
    # under the identity project; clean must enumerate what up actually
    # named). Drives the container, volume, and network passes below.
    deploy_cfg = config.get("deploy", {})
    tagged = bool(deploy_cfg.get("project_name")) and bool(deploy_cfg.get("environment_tag"))
    stack_projects = _stack_compose_projects(repo_root, config, selection)

    # CIU-191: with shared (non per-instance) deploy tags the name prefix and the
    # compose project name select EVERY checkout's objects, so each candidate
    # must also prove ownership by label. The owner is this checkout's own
    # generated identity, never the ambient environment. Untagged selections
    # use identity-derived project names, which are already per-instance.
    owner = _clean_owner(repo_root)
    name_owner = owner if tagged else None
    skipped: list[tuple[str, str]] = []
    if tagged and owner is not None and owner.unattributable:
        error(
            f"[CIU-191] {repo_root} is a managed worktree but records no instance id, "
            "so the objects that share its deploy tags cannot be attributed to it; "
            "refusing to clean. Run `ciu env generate` in that worktree first."
        )
        return 1
    # CIU-200: render every selected stack and evaluate reset's config
    # preconditions BEFORE anything is removed. A refusal found only when
    # step 2 reaches the stack leaves the containers step 1 already removed
    # gone and the volumes/vol-* dirs/rendered files standing (CIU-198's shape).
    # The re-render MUST carry the selection facts (S3.12): a consumer template
    # referencing ciu.deployed_stacks renders during clean exactly as during
    # up — omitting the context would crash mid-teardown (review B2).
    rendered = render_selected_stacks(
        repo_root, profile, selection,
        ciu_context=profiles_pkg.render_ciu_context(profile, selection),
    )
    reset_refusals: list[str] = []
    one_shot_refusals: list[str] = []
    for entry in selection:
        rel = entry["path"]
        if rel not in rendered or not (repo_root / rel).resolve().is_dir():
            continue
        merged_config = config_model.deep_merge(config, rendered[rel])
        reason = engine.reset_refusal(merged_config)
        if reason:
            reset_refusals.append(f"{rel}: {reason}")
            continue
        if phases_pkg.service_shipped(entry.get("service", {})):
            continue  # shipped stacks never reach reset_service (step 2)
        # CIU-141: `down --remove-orphans` would stop another checkout's or
        # stack's `ciu run` one-shots in this Compose project. reset_service
        # refuses then, but only after step 1 has already removed containers,
        # so evaluate the same guard here, before anything is removed.
        try:
            engine.guard_clean_stack(
                merged_config, (repo_root / rel).resolve(), repo_root=repo_root,
            )
        except (engine.ComposeError, ValueError) as exc:
            # ValueError: the compose project cannot be determined (project_name
            # without environment_tag or identity facts). It is a refusal found
            # before anything is removed; --ignore-errors still falls through to
            # step 2, whose "reset failed" report is the old best-effort path.
            one_shot_refusals.append(f"{rel}: {exc}")
        except FileNotFoundError:
            pass  # no docker: the removal steps below report it (CIU-137)
    if plan_only:
        # `--dry-run`: print the plan and stop. The destructive passes below
        # never run, and the real clean does not re-print it (the plan is the
        # caller's pre-confirmation step, e.g. `ciu worktree rm`).
        plan_rc = _print_clean_plan(
            repo_root, config, stack_projects,
            tagged=tagged, owner=owner, name_owner=name_owner, stack_scoped=stack_scoped,
        )
        for message in reset_refusals:
            error(f"plan: clean would refuse to reset {message}")
        for message in one_shot_refusals:
            error(f"plan: clean would refuse: {message}")
        return 1 if (reset_refusals or one_shot_refusals) else plan_rc
    if (reset_refusals or one_shot_refusals) and not ignore_errors:
        for message in reset_refusals:
            error(f"[CIU-200] clean refuses to reset {message}; nothing was removed")
        for message in one_shot_refusals:
            error(f"[CIU-141] clean refuses: {message}; nothing was removed")
        return 1

    # Step 1: stop + remove project containers. all_states=True so an exited
    # one-shot init/sidecar (e.g. *-vault-init) is removed too — otherwise it
    # pins the project's named volumes through teardown (CIU-3, S6.4).
    # Tagged: the anchored S7.8 name-prefix pass (unchanged). Tags absent:
    # that prefix cannot match an identity-named shipped stack's containers,
    # so enumerate by the compose project label instead (CIU-46); a daemon
    # failure here fails the clean but does not abort the remaining passes.
    try:
        containers = _teardown_containers(
            config, stack_projects,
            tagged=tagged, name_owner=name_owner, stack_scoped=stack_scoped,
            skipped=skipped,
        )
    except ValueError as exc:
        error(f"container enumeration failed (S6.4a): {exc}")
        rc = 1
        containers = []
    if containers:
        info(f"Removing {len(containers)} container(s): {', '.join(containers)}")
        result = procutil.docker(["rm", "-f", *containers], check=False)
        if result.returncode != 0:
            warn(f"docker rm failed: {result.stderr}")

    # Step 2: per-stack reset (down -v + vol-*/rendered), COMPOSE_PROFILES='*'.
    # (The selection-aware render happened above, before step 1: CIU-200.)
    saved_profiles = os.environ.get("COMPOSE_PROFILES")
    os.environ["COMPOSE_PROFILES"] = "*"
    try:
        for entry in selection:
            rel = entry["path"]
            stack_dir = (repo_root / rel).resolve()
            if not stack_dir.is_dir():
                continue
            # A shipped stack deliberately has no rendered CIU configuration
            # (S8.5/S8.6): ``run_shipped`` consumes its maintainer-owned
            # docker-compose.yml directly.  Step 1's project-container
            # removal and Step 3's project-volume removal already clean its
            # runtime state; routing it through reset_service would index a
            # non-existent rendered config and turn an otherwise successful
            # clean into a false failure.
            if phases_pkg.service_shipped(entry.get("service", {})):
                info(f"Skipping CIU-native reset for shipped stack: {rel}")
                continue
            merged = config_model.deep_merge(config, rendered[rel])
            try:
                engine.reset_service(merged, stack_dir, assume_yes=True, repo_root=repo_root)
            except Exception as exc:  # noqa: BLE001 — clean is best-effort per stack
                error(f"reset failed for {rel}: {exc}")
                rc = 1
                if not ignore_errors:
                    break
    finally:
        if saved_profiles is None:
            os.environ.pop("COMPOSE_PROFILES", None)
        else:
            os.environ["COMPOSE_PROFILES"] = saved_profiles

    # Step 3: remove project volumes — the {project}-{env}-* name pass (S6.4)
    # plus the compose-label pass per selected stack's project (CIU-43: named
    # volumes like <project>-vault-data carry the bare project prefix and no
    # instance tag, so the name pass never saw them; CIU-46: stack_projects
    # also carries the identity-derived names when the deploy tags are absent).
    volumes_unverified = False
    try:
        survivors = _remove_project_volumes(
            config, stack_projects=stack_projects, owner=name_owner, skipped=skipped,
            name_pass=not stack_scoped,
        )
    except (ValueError, FileNotFoundError) as exc:
        # Indeterminate volume state fails the clean (review B3): never fold
        # "could not enumerate" into "nothing to remove".
        error(f"volume enumeration failed (S6.4a): {exc}")
        volumes_unverified = True
        rc = 1
        survivors = []

    # Step 4 (S6.4a / CIU-43): remove identity-scoped networks. The workspace
    # identity network comes from THIS workspace's own generated identity facts; the per-stack
    # ``<compose-project>_default`` networks come from the S8.7 project names.
    target_networks, keep_networks, network_errors, identity_network = _clean_network_targets(
        repo_root, config, stack_projects, tagged=tagged, stack_scoped=stack_scoped,
    )
    for message in network_errors:
        error(message)
        rc = 1
    # CIU-191 / F1: a network with an endpoint that is not provably this
    # owner's (and not a container removed above) is kept, never disconnected.
    target_networks, foreign_kept = _split_foreign_endpoint_networks(
        target_networks, owner, exempt=identity_network,
    )
    for net, reason in foreign_kept:
        keep_networks.setdefault(net, reason)
    removed_nets, blocked_nets = _remove_identity_networks(target_networks)
    if removed_nets:
        info(f"Removed {len(removed_nets)} network(s): {', '.join(removed_nets)}")
    announced_keeps: list[str] = []
    for net, reason in keep_networks.items():
        try:
            if _network_exists(net):
                info(f"kept: {net} ({reason})")
                announced_keeps.append(net)
        except ValueError as exc:
            warn(f"kept-network check failed for {net!r}: {exc}")

    # Step 5: enforce the post-clean invariant — zero project containers, zero
    # project volumes, and zero UNKEPT identity-scoped networks remain. A
    # survivor is an ERROR (not a warning): it almost always means a container
    # still references it or an endpoint refused to disconnect, exactly the
    # silent-stale-state failures CIU-3 and CIU-43 closed. Degrade gracefully
    # if docker became unavailable mid-clean so the action still returns its
    # own typed result instead of escaping as an exception.
    untagged_unverifiable = False
    try:
        # CIU-46: a tags-absent selection's containers carry the
        # workspace-identity project, not the S7.8 name prefix — enumerate by
        # label. A stack-scoped clean (R4) always takes that exact pass, so a
        # sibling stack's containers are never a candidate.
        remaining_containers = _teardown_containers(
            config, stack_projects,
            tagged=tagged, name_owner=name_owner, stack_scoped=stack_scoped,
        )
    except ValueError as exc:
        if tagged:
            # Tagged path keeps its pre-CIU-46 degradation: docker gone
            # mid-clean degrades to warn (documented S6.4 behavior).
            warn(f"post-clean container check skipped (docker unavailable): {exc}")
            remaining_containers = []
        else:
            # Review fix (B3 symmetry): the tags-absent enumeration is this
            # wave's own proof-of-removal pass; an UNVERIFIABLE set fails the
            # clean like unverifiable volumes/networks — indeterminacy never
            # folds into 'clean complete'.
            error(
                f"post-clean invariant unverifiable (S6.4): project containers "
                f"could not be enumerated — {exc}"
            )
            rc = 1
            untagged_unverifiable = True
            remaining_containers = []
    if remaining_containers:
        error(
            f"post-clean invariant violated (S6.4): {len(remaining_containers)} "
            f"project container(s) remain: {', '.join(remaining_containers)}"
        )
        rc = 1
    if survivors:
        error(
            f"post-clean invariant violated (S6.4): {len(survivors)} project "
            f"volume(s) survived removal: {', '.join(survivors)} — most likely "
            "still referenced by a container that was not torn down"
        )
        rc = 1
    if volumes_unverified:
        error(
            "post-clean invariant unverifiable (S6.4): project volumes could "
            "not be enumerated — clean cannot certify a complete teardown"
        )
        rc = 1

    # Network invariant from Docker STATE (never from command diagnostics):
    # every targeted network must be gone. An UNVERIFIABLE network is a
    # violation too — indeterminate never folds into "gone" (review B3).
    for net in dict.fromkeys([*target_networks, *keep_networks]):
        try:
            still_there = _network_exists(net)
        except ValueError as exc:
            error(
                f"post-clean invariant unverifiable (S6.4a): network {net!r} "
                f"could not be checked — {exc}"
            )
            rc = 1
            continue
        if net in keep_networks or not still_there:
            continue
        reason = next((r for n, r in blocked_nets if n == net), "survived removal")
        error(f"post-clean invariant violated (S6.4a): network {net!r} remains — {reason}")
        rc = 1

    # S16.9 (CIU-25 substrate) — ON SUCCESS ONLY: a clean that verified its own
    # post-clean invariant has removed exactly the resources the lease claimed,
    # so the claim is dropped. A clean that failed ANY of the passes above
    # leaves the lease exactly as it was: a lease over resources that may still
    # be standing is the whole signal a future reap reads, and erasing it on a
    # failed teardown would manufacture "unowned" out of "we don't know".
    # A checkout with no instance record (PRIMARY/unmanaged) is untouched.
    if rc == 0 and not stack_scoped:
        try:
            worktree_pkg.release_own_lease(repo_root)
        except worktree_pkg.WorktreeError as exc:
            # WARN, not a clean failure. What `clean` certifies is that the
            # project's containers/volumes/networks are gone, and they are —
            # a record too malformed to parse is a pre-existing S16 defect
            # (`ciu worktree inspect` reports it loudly) that this teardown
            # neither caused nor can repair. Failing here would let one broken
            # record block every future teardown. It is also the SAFE
            # direction: an uncleared lease reads as "still owned", so a
            # future reap refuses rather than destroys.
            warn(f"S16.9 lease not cleared (record unreadable): {exc}")

    # S6.4b (CIU-60) — opt-in workspace reset, LAST and ON SUCCESS ONLY. See
    # the docstring: a failed teardown keeps the overlay (and ciu.env), because
    # they carry the workspace identity a retry (and any manual cleanup)
    # resolves from.
    if vanilla:
        if rc == 0:
            rc = _remove_vanilla_reset_files(repo_root) or rc
        else:
            warn(
                "--vanilla skipped: the teardown above did not complete, so "
                f"{', '.join(VANILLA_RESET_FILES)} are kept for the retry"
            )

    if rc == 0:
        # Name only what was verified present — claiming a keep of an absent
        # network would overstate what happened.
        if announced_keeps:
            kept = ", ".join(sorted(announced_keeps))
            success(f"clean complete (kept: {kept})")
        else:
            success("clean complete")
    else:
        error("clean completed with errors")
    return rc


def _list_project_volumes(
    config: dict,
    *,
    owner: Optional[_CleanOwner] = None,
    skipped: Optional[list[tuple[str, str]]] = None,
) -> list[str]:
    """Return docker volume names matching ``{project}-{env}-*`` (or [] if none/
    no project naming / docker unavailable).

    With *owner* (CIU-191) the prefix match is only a candidate; the ownership
    labels must prove it, and non-owned candidates go to *skipped*.
    """
    deploy_cfg = config.get("deploy", {})
    project = deploy_cfg.get("project_name")
    env_tag = deploy_cfg.get("environment_tag")
    if not project or not env_tag:
        return []
    prefix = f"{project}-{env_tag}-"
    if owner is not None:
        return _owned_names(
            ["volume", "ls", "--format", _OWNER_LABEL_FORMAT_VOLUME],
            owner, skipped if skipped is not None else [],
            what="docker volume ls", name_ok=lambda n: n.startswith(prefix),
        )
    try:
        result = procutil.docker(["volume", "ls", "--format", "{{.Name}}"], check=False)
    except FileNotFoundError:
        return []
    if result.returncode != 0:
        return []
    return [
        v.strip()
        for v in (result.stdout or "").splitlines()
        if v.strip().startswith(prefix)
    ]


def _list_stack_project_volumes(
    stack_projects: list[str],
    *,
    owner: Optional[_CleanOwner] = None,
    skipped: Optional[list[tuple[str, str]]] = None,
) -> list[str]:
    """Volumes compose created for the given S8.7 projects (label filter).

    CIU-43: a stack's named volumes (e.g. ``<project>-vault-data``) carry the
    bare project prefix without the instance tag, so the ``{project}-{env}-*``
    name pass never matched them. Compose labels every volume it creates with
    ``com.docker.compose.project``, which is an exact per-project enumeration —
    no broad glob that could eat an unrelated project's volumes.
    """
    found: list[str] = []
    for project in stack_projects:
        if owner is not None:
            # CIU-191: a compose project name is shared by every checkout with
            # the same (non per-instance) deploy tags; labels prove ownership.
            found.extend(_owned_names(
                [
                    "volume", "ls",
                    "--filter", f"label=com.docker.compose.project={project}",
                    "--format", _OWNER_LABEL_FORMAT_VOLUME,
                ],
                owner, skipped if skipped is not None else [],
                what=f"docker volume ls for compose project {project!r}",
            ))
            continue
        result = procutil.docker(
            [
                "volume", "ls",
                "--filter", f"label=com.docker.compose.project={project}",
                "--format", "{{.Name}}",
            ],
            check=False,
        )
        if result.returncode != 0:
            # Indeterminate is NOT empty (review B3): the caller fails the
            # clean rather than reporting success over unverified volumes.
            raise ValueError(
                f"[S6.4a] docker volume ls failed for compose project "
                f"{project!r}: {(result.stderr or '').strip()}"
            )
        found.extend(v.strip() for v in (result.stdout or "").splitlines() if v.strip())
    return sorted(set(found))


def _project_volumes_to_remove(
    config: dict,
    *,
    stack_projects: Optional[list[str]] = None,
    owner: Optional[_CleanOwner] = None,
    skipped: Optional[list[tuple[str, str]]] = None,
    name_pass: bool = True,
) -> list[str]:
    """The volumes a clean would remove: name pass plus compose-label pass.

    *name_pass* False (CIU-242's ``clean --dir``) drops the S7.8
    ``{project}-{env}-*`` name pass, which matches every stack of this checkout
    and would delete a sibling's named volumes; the exact per-project label pass
    for the scoped selection remains (R4).
    """
    vols = _list_project_volumes(config, owner=owner, skipped=skipped) if name_pass else []
    if stack_projects:
        # A label-pass failure is indeterminate (B3): surface it so clean
        # fails closed instead of reporting success over unverified volumes.
        labeled = _list_stack_project_volumes(stack_projects, owner=owner, skipped=skipped)
        vols = sorted(set(vols) | set(labeled))
    return vols


def _remove_project_volumes(
    config: dict,
    *,
    stack_projects: Optional[list[str]] = None,
    owner: Optional[_CleanOwner] = None,
    skipped: Optional[list[tuple[str, str]]] = None,
    name_pass: bool = True,
) -> list[str]:
    """Remove project volumes (name pass + optional compose-label pass).

    Returns the list of volumes that **survived** removal (empty = fully clean).
    ``docker volume rm`` only warns on failure here; the caller re-checks and
    treats survivors as a hard error so a "volume is in use" no longer passes
    silently and leaves stale state behind (CIU-3, S6.4 post-clean invariant).
    *stack_projects* (CIU-43) adds the per-stack compose-label enumeration that
    catches bare-project-prefix named volumes; ``None`` preserves the old
    name-pass-only behavior for callers without selection context.
    *name_pass* is forwarded to :func:`_project_volumes_to_remove`; False keeps
    the removal inside the scoped selection (CIU-242, R4).
    """
    vols = _project_volumes_to_remove(
        config, stack_projects=stack_projects, owner=owner, skipped=skipped,
        name_pass=name_pass,
    )
    if not vols:
        return []
    info(f"Removing {len(vols)} project volume(s): {', '.join(vols)}")
    rm = procutil.docker(["volume", "rm", *vols], check=False)
    if rm.returncode != 0:
        warn(f"docker volume rm reported errors: {rm.stderr}")
    # Re-list: rm may have partially failed (a volume pinned by a surviving
    # container). Survivors are reported as an error by action_clean.
    return _project_volumes_to_remove(
        config, stack_projects=stack_projects, owner=owner, skipped=skipped,
        name_pass=name_pass,
    )


# ===========================================================================
# list-profiles / list-phases (S7.4 / S7.1, J)
# ===========================================================================


def action_list_phases(config: dict) -> int:
    """--list-phases: print numerically-ordered phases with service counts (S7.1)."""
    phases_cfg = config.get("deploy", {}).get("phases", {})
    control = config.get("deploy", {}).get("control", {})
    info("Deployment phases (numeric order, S7.1):")
    try:
        ordered = phases_pkg.ordered_phases(phases_cfg)
    except ValueError as exc:
        error(str(exc))
        return 2
    if not ordered:
        info("  (none defined)")
        return 0
    for _num, key, data in ordered:
        services = data.get("services", [])
        enabled = [s for s in services if phases_pkg.service_enabled(s, control) and s.get("path")]
        name = data.get("name", key)
        info(f"  {key} ({name}): {len(enabled)} enabled service(s)")
        for s in enabled:
            label = s.get("name") or Path(s.get("path", "")).name
            info(f"      - {label} [{s.get('path')}]")
    return 0


def action_list_profiles(config: dict, *, json_output: bool = False) -> int:
    """--list-profiles: print profiles with phases/stacks/compose_profiles/topology (S7.4).

    With *json_output* the same facts are written as ONE versioned JSON document
    (``ciu show profiles --json``); nothing else reaches stdout.
    """
    profiles_table = config.get("deploy", {}).get("profiles", {})
    if json_output:
        document = {
            "schema_version": 1,
            "profiles": {
                name: {
                    "phases": (profiles_table[name] or {}).get("phases", []),
                    "stacks": (profiles_table[name] or {}).get("stacks", []),
                    "compose_profiles": (profiles_table[name] or {}).get("compose_profiles", []),
                    "topology_overrides": sorted(
                        ((profiles_table[name] or {}).get("topology_overrides") or {}).keys()
                    ),
                }
                for name in sorted(profiles_table)
            },
        }
        print(json.dumps(document, sort_keys=True))
        return 0
    info("Host profiles (S7.4):")
    if not profiles_table:
        info("  (none defined — the default profile deploys all phases)")
        return 0
    for name in sorted(profiles_table):
        pdata = profiles_table[name] or {}
        info(f"  {name}:")
        info(f"      phases:           {pdata.get('phases', [])}")
        info(f"      stacks:           {pdata.get('stacks', [])}")
        info(f"      compose_profiles: {pdata.get('compose_profiles', [])}")
        topo = pdata.get("topology_overrides", {})
        info(f"      topology_overrides keys: {sorted(topo.keys()) if isinstance(topo, dict) else topo}")
    return 0


# ===========================================================================
# generate-env (S2.8 bootstrap)
# ===========================================================================


def action_generate_env(
    define_root: Optional[Path],
    dir_hint: Path,
    *,
    allocation_lock_held: bool = False,
    offline: bool = False,
    online: bool = False,
) -> int:
    """--generate-env: the single bootstrap entry point (S2.8). Returns exit code.

    ``offline``/``online`` (CIU-248) are per-invocation overrides of the root's
    own ``[ciu] offline = true`` declaration: ``offline`` forces the offline
    identity (``up --dry-run`` passes it), ``online`` forces a real Docker
    identity for this host lane. Neither is an ambient variable and neither has
    a default.

    This is the handler of ``ciu env generate`` (and of the identity child
    worktree preparation runs), so it passes ``report_only=True``: generation
    is the identity verb and REPORTS the network step it would perform in
    place of performing it (CIU-162). The real ``ciu up`` creates and attaches.
    """
    info("Generating ciu.env (S2.8 bootstrap)...")
    env_root = resolve_env_root(
        start_dir=dir_hint,
        define_root=define_root,
        defaults_filename=GLOBAL_CONFIG_DEFAULTS,
    )
    env_path = bootstrap_env_init(
        env_root,
        allocation_lock_held=allocation_lock_held,
        offline=offline,
        online=online,
        report_only=True,
    )
    success(f"Generated {env_path}")
    return 0


# ===========================================================================
# CLI parsing (S10.2)
# ===========================================================================


def build_action_sequence(argv: list[str]) -> list[str]:
    """Ordered action list from CLI args (S10.2 retained action surface).

    *argv* is the argument list WITHOUT the program name (i.e. ``sys.argv[1:]``).
    Recognised action flags (in the order they appear): --deploy, --stop,
    --clean, --healthcheck, --render-toml, --build, --build-no-cache,
    --list-phases, --list-profiles. Unknown args are ignored here (argparse
    validates them). Returns canonical action names.
    """
    action_flags = {
        "--deploy": "deploy",
        "--stop": "stop",
        "--clean": "clean",
        "--healthcheck": "healthcheck",
        "--preflight": "preflight",
        "--check": "check",
        "--graph": "graph",
        "--render-toml": "render_toml",
        "--list-phases": "list_phases",
        "--list-profiles": "list_profiles",
    }
    return [action_flags[arg] for arg in argv if arg in action_flags]


def build_argument_parser() -> CiuArgumentParser:
    """Build the profile/multi-stack parser for ``ciu up`` (S10.2)."""
    parser = CiuArgumentParser(
        description=f"CIU-deploy {get_cli_version()}: deployment orchestrator (S7).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[build_up_action_parent()],
        epilog="""
Host profiles (--profile) select which stacks run on THIS host (S7.4); compose
profiles (compose_profiles in a profile/service) select which services inside a
stack are activated. They are distinct (S7.5a).

Examples:
  ciu-deploy --deploy                       # deploy the active profile's phases
  ciu-deploy --profile core_infra --deploy  # deploy a named host profile
  ciu-deploy --phases 1,2 --deploy          # restrict to phase_1, phase_2
  ciu-deploy --deploy --healthcheck         # deploy then gate health (S7.7)
  ciu-deploy --render-toml                  # render global + selected stack TOML
  ciu-deploy --stop                         # stop project containers
  ciu-deploy --clean -y                     # remove containers/volumes/rendered
  ciu-deploy --clean --vanilla -y           # ...and reset ciu.env/global config
  ciu-deploy --clean -y --i-understand-this-is-protected  # ...against a [deploy] protected = true instance (CIU-105)
  ciu-deploy --list-profiles                # show host profiles
  ciu-deploy --list-phases                  # show numbered phases
""",
    )

    actions = parser.add_argument_group("Profile actions")
    actions.add_argument("--stop", action="store_true", help="Stop project containers (preserve volumes)")
    actions.add_argument("--clean", action="store_true", help="Remove containers, volumes, rendered artifacts")
    actions.add_argument("--preflight", action="store_true",
                         help="Probe healthcheck tool availability in service images (ciu status --preflight)")
    actions.add_argument("--check", action="store_true",
                         help="Validate the requires/provides dependency graph (no deploy)")
    actions.add_argument("--graph", action="store_true",
                         help="Render the requires/provides dependency graph (no deploy)")
    actions.add_argument("--render-toml", dest="render_toml", action="store_true",
                         help="Render global + selected stack configs and stop (S8.3 step 3)")
    actions.add_argument("--list-phases", dest="list_phases", action="store_true",
                         help="List numbered phases with service counts (S7.1)")
    actions.add_argument("--list-profiles", dest="list_profiles", action="store_true",
                         help="List host profiles (replaces v1 --list-groups) (S7.4)")

    control = parser.add_argument_group("Control")
    control.add_argument("--profile", action="append", default=None, metavar="NAME",
                         help=(
                             "Service profile(s) to activate (repeatable; comma form also "
                             "accepted: --profile core,db). "
                             "Default: env CIU_SERVICES_PROFILE (Seam 4 / S7.5)."
                         ))
    control.add_argument("--mode", default=None, metavar="NAME",
                         help="Render the named mode this root declares in "
                              "[deploy.modes.<name>] (CIU-249): its override "
                              "template(s) merge over each stack's base render as "
                              "real Compose overlays. Without this flag the root's "
                              "declared [deploy] default_mode applies")
    control.add_argument("--phases", default=None, metavar="N,M",
                         help="Comma-separated phase numbers to restrict to (e.g. 1,2)")
    control.add_argument("-y", "--yes", action="store_true",
                         help="Non-interactive: auto-confirm prompts")
    control.add_argument("--i-understand-this-is-protected",
                         dest="i_understand_this_is_protected", action="store_true",
                         help="Required IN ADDITION to -y for --stop/--clean against "
                              "an instance whose [deploy] table declares "
                              "protected = true (CIU-105); -y alone refuses")
    control.add_argument("--ignore-errors", dest="ignore_errors", action="store_true",
                         help="Continue past failures (final exit is still 1) (S7.3)")
    control.add_argument("--vanilla", action="store_true",
                         help="With --clean: ALSO remove this workspace's "
                              # Enumerated from VANILLA_RESET_FILES, never
                              # restated: a hand-written list here drifted from
                              # the real set the moment ciu-P47 added a file to
                              # it, and a count word ("all three") drifts twice.
                              f"{', '.join(VANILLA_RESET_FILES)} — a full "
                              "reset to freshly-cloned state (S6.4b). Without "
                              "it, clean leaves every one of them untouched")
    control.add_argument("--dry-run", dest="dry_run", action="store_true",
                         help="Run the pipeline but skip docker compose up (S8.3)")
    control.add_argument("--root-folder", dest="define_root", type=Path, default=None,
                         metavar="PATH", help="Repository root override (S1.1)")
    control.add_argument("--update-cert-permission", dest="update_cert_permission", action="store_true",
                         help="Update Let's Encrypt cert permissions (requires root)")
    control.add_argument("--strict", action="store_true",
                         help="Preflight: treat any missing-tool warning as a hard failure (exit 1)")
    control.add_argument("--no-preflight", dest="no_preflight", action="store_true",
                         help="Skip provisioning + governance-slice preflight checks (break-glass)")
    control.add_argument("--skip-check", dest="skip_check", action="store_true",
                         help="Skip the `ciu check` static preflight that `ciu up` "
                              "runs by default before STEP 1 (S13.4a/CIU-64) "
                              "(break-glass)")
    control.add_argument("--ignore-mismatch", "--force", dest="ignore_mismatch",
                         action="store_true",
                         help="S17.2 (`ciu provenance`): run even when a "
                              "container was built from a different commit — "
                              "the result then describes the OLD artifact")
    control.add_argument("--live", action="store_true",
                         help="With --check: also probe live state (Vault/Postgres/MinIO/Consul/Docker)")
    control.add_argument("--json", dest="json_output", action="store_true", default=False,
                         help="With --check: emit the per-stage config-check report as "
                              "one versioned JSON object (S13.4a)")
    control.add_argument("--format", dest="graph_format", default="mermaid",
                         choices=["mermaid", "dot", "json"],
                         help="With --graph: output format (default: mermaid)")
    control.add_argument("--host", default=None, metavar="NAME",
                         help="Remote host name (from hosts inventory): push-deploy via SSH (SPEC J)")
    control.add_argument("--thin", action="store_true", default=False,
                         help="With --host: docker-optional push→activate mode (S14.6)")
    control.add_argument("--version", action="version", version=f"ciu-deploy {get_cli_version()}")

    return parser


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """Argparse for ``ciu-deploy`` (S10.2). NOTE: --groups is NOT defined."""
    return build_argument_parser().parse_args(argv)


def _parse_phase_filter(raw: Optional[str]) -> Optional[set[str]]:
    """Parse ``--phases 1,2,10`` into {'phase_1','phase_2','phase_10'} (S7.1).

    Raises ValueError (→ exit 2) on a non-numeric entry.
    """
    if not raw:
        return None
    keys: set[str] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise ValueError(
                f"[ERROR] invalid --phases entry {part!r}; use comma-separated "
                "numbers (e.g. 1,2,10)"
            )
        keys.add(f"phase_{int(part)}")
    return keys or None


# ===========================================================================
# main() — single exit point; maps to S10.3 via engine._exit_code_for
# ===========================================================================


def main(argv: Optional[list[str]] = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parse_args(raw)
    except SystemExit as exc:  # argparse error → S10.3 exit 2
        return 2 if exc.code not in (0, None) else 0

    try:
        return _run(args, raw)
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 — single exit point (S7.3 / S10.3)
        error(str(exc))
        return engine._exit_code_for(exc)


def _run(args: argparse.Namespace, raw: list[str]) -> int:
    """Drive the requested actions. Returns an int (no sys.exit; S7.3)."""

    # CIU-84: `_run`'s OWN top-level prose (as opposed to `action_check`'s,
    # which already gates every line it prints through its local `say`/
    # `complain` closures) printed unconditionally with `info()` — straight
    # to stdout — regardless of `--json`. `--json` is documented as
    # meaningful "With --check" only (S13.4a: the JSON document is the ONLY
    # thing that action puts on stdout), so every one of `_run`'s own
    # info() calls below routes to stderr instead whenever `--json` is set,
    # rather than tracking exactly which action combination would actually
    # reach `_emit_check_report` — the simpler invariant ("no `_run`-level
    # prose on stdout under --json, full stop") is also the more robust one:
    # it stays correct even if a future action combination changes which of
    # these lines run before `check` dispatches. Same idiom CIU-75's
    # deprecation-notice fix and CIU-62's identity-degradation warning
    # already established for exactly this reason.
    #
    # `--format json` (S13.5, `ciu graph`) gets the identical treatment: S13.4a's
    # own prose named this exact leak as shared with `ciu graph --format
    # json` ("the orchestrator's own [INFO] lines still precede the document
    # on stdout"), and S13.5's own contract ("only the graph itself goes to
    # stdout") was equally false for the same `_run`-level reason before this
    # fix. `action_graph`'s OWN internal `info()`/`error()` calls (its empty-
    # selection note, its shape/provisioning-validation error paths) are a
    # SEPARATE, still-open gap — not `_run`-level, and out of THIS package's
    # scope — filed as CIU-86.
    def _run_info(msg: str) -> None:
        # getattr, not args.json_output: matches the rest of this function's
        # own established idiom for this exact attribute (e.g. the
        # action_check call below), and keeps a hand-built argparse.Namespace
        # missing the attribute (several unit tests construct one directly)
        # defaulting to non-json prose rather than raising AttributeError.
        wants_pure_stdout = (
            getattr(args, "json_output", False)
            or getattr(args, "graph_format", None) == "json"
        )
        if wants_pure_stdout:
            print(f"[INFO] {msg}", file=sys.stderr, flush=True)
        else:
            info(msg)

    # --- env bootstrap (S2 / S2.8) ---
    define_root = Path(args.define_root).resolve() if args.define_root else None

    bootstrap_workspace_env(
        start_dir=Path.cwd(),
        define_root=define_root,
        defaults_filename=GLOBAL_CONFIG_DEFAULTS,
        generate_env=False,
        update_cert_permission=args.update_cert_permission,
        required_keys=REQUIRED_KEYS_CORE,
        offline=args.dry_run,
    )

    # S1.2 — enforce from the INVOCATION dir (cwd), NOT the resolved repo_root.
    # A contaminated $REPO_ROOT is exactly what this guards, and detecting from the
    # resolved root would inspect the wrong repo's marker and silently pass (the
    # render-path bug). Mirrors engine.main_execution's working_dir call.
    enforce_standalone_root(Path.cwd())

    # The resolver owns the invocation-directory default.  Keeping this call
    # to its public one-argument form also preserves the adapter seam used by
    # callers that replace the resolver for bounded orchestration tests.
    repo_root = resolve_repo_root(define_root)

    requested_actions = build_action_sequence(raw)

    # --- config + profile (S3.3 / S7.4 / Seam 4) ---
    if requested_actions == ["list_profiles"]:
        global_cfg = load_global_config(repo_root, write_rendered=False)
    else:
        # Keep the established one-argument call on write-capable paths. Aside
        # from preserving the adapter seam, the loader's default is the
        # existing write behavior; only the read-only listing needs to opt out.
        global_cfg = load_global_config(repo_root)
    # args.profile is now a list[str] | None (action="append"). Expand any
    # comma forms so --profile core,db behaves like --profile core --profile db.
    raw_profiles = args.profile  # list[str] | None
    if raw_profiles:
        expanded: list[str] = []
        for entry in raw_profiles:
            for part in entry.split(","):
                part = part.strip()
                if part:
                    expanded.append(part)
        cli_profiles: list[str] | None = expanded if expanded else None
    else:
        cli_profiles = None
    profile = resolve_profiles(global_cfg, cli_profiles)
    _run_info(f"Active service profile(s): {profile.name or '(default — all phases)'}")

    cli_phases = _parse_phase_filter(args.phases)
    selection = build_selection(profile, cli_phases)

    # --- action ordering (S10.2): explicit order, else default deploy ---
    actions = requested_actions
    if not actions:
        actions = ["deploy"]
        _run_info("No action specified; defaulting to --deploy")

    # CIU-249: --mode selects WHICH FILES a stack RENDERS, so it is meaningful
    # only where a stack actually renders. Any other action combination would
    # accept the flag and silently ignore it, which is a masked default rather
    # than a safety net — refuse instead, before any work runs.
    mode_name = getattr(args, "mode", None)
    if mode_name is not None and "deploy" not in actions:
        error(
            "[CIU-249] --mode selects the compose file set a stack renders, so "
            f"it applies to a deploy; this invocation runs {', '.join(actions)}"
        )
        return 2
    rc = 0
    deploy_needs_preflight = any(a in ("deploy",) for a in actions)
    if deploy_needs_preflight and not args.dry_run:
        # CIU-248: an offline root's identity carries the placeholder Docker
        # group id. Refuse BEFORE the workspace network create below, so a
        # deploy attempt neither mutates the host nor fails later with an
        # unrelated Docker error; renders, graph and check stay unaffected.
        refuse_offline_gid()
    if deploy_needs_preflight:
        # CIU-205: refuse a selection that conflicts with this checkout's
        # opt-in selection record before any render or Docker mutation; the
        # first stack's engine run writes the record.
        selection_record.enforce(
            repo_root, global_cfg,
            profiles_pkg.render_ciu_context(profile, selection)["selected_profiles"],
            write=False,
        )

    # Vault + registry preflight BEFORE any phase runs (S7.6 / S7.9), only for
    # actions that actually start stacks.
    # vault_preflight / registry_preflight now raise on failure (ValueError →
    # exit 2 via engine._exit_code_for; VaultError → exit 1) — the outer
    # try/except in main() catches and maps them.
    rendered: Optional[dict[str, dict]] = None
    if deploy_needs_preflight and not args.dry_run:
        rendered = render_selected_stacks(
            repo_root, profile, selection,
            ciu_context=profiles_pkg.render_ciu_context(profile, selection),
        )
        # CIU-64: the broadest static gate runs FIRST, so an operator with a
        # config defect gets the whole `ciu check` report in one pass rather
        # than being stopped by whichever narrower preflight below happens to
        # fire first.
        check_preflight(
            repo_root, profile, selection, rendered,
            skip_check=getattr(args, 'skip_check', False),
        )
        vault_preflight(repo_root, profile, selection, rendered)
        producer_preflight(profile, selection, rendered)
        provisioning_preflight(
            repo_root, profile, selection, rendered,
            no_preflight=getattr(args, 'no_preflight', False),
            probe=False,  # static lint up-front; live probing runs per-phase in action_deploy
        )
        registry_preflight(profile.config)
        # NOT an image-provenance check. S17.2 is deliberately a TEST-time gate
        # (`ciu provenance`), not a deploy-time one: at deploy the question is
        # "did I bake?", which surfaces immediately; the question that produces
        # bad EVIDENCE is asked later, against an already-running stack.
        governance_slice_preflight(
            repo_root, profile, selection, rendered,
            no_preflight=getattr(args, 'no_preflight', False),
        )
        # Ensure the workspace network exists before compose (devcontainer no-op
        # off-devcontainer); reads the profile-resolved auto_connect setting.
        ensure_workspace_network(
            auto_connect=profile.config.get("ciu", {}).get("auto_connect_network", True)
        )
    elif deploy_needs_preflight and args.dry_run:
        # Dry-run still validates misplaced directives + vault ordering (no token
        # I/O is forced because the engine won't start anything), matching S8.3
        # "everything else runs" intent.
        rendered = render_selected_stacks(
            repo_root, profile, selection,
            ciu_context=profiles_pkg.render_ciu_context(profile, selection),
        )
        # CIU-64: --dry-run gets the same static gate. It is side-effect-free
        # either way, and a dry run exists precisely to find this class of
        # defect before a real one.
        check_preflight(
            repo_root, profile, selection, rendered,
            skip_check=getattr(args, 'skip_check', False),
        )
        vault_preflight(repo_root, profile, selection, rendered)
        producer_preflight(profile, selection, rendered)
        provisioning_preflight(
            repo_root, profile, selection, rendered,
            no_preflight=getattr(args, 'no_preflight', False),
            probe=False,  # static lint up-front; live probing runs per-phase in action_deploy
        )
        governance_slice_preflight(
            repo_root, profile, selection, rendered,
            no_preflight=getattr(args, 'no_preflight', False),
        )

    # S7.7 inter-phase health gate. Explicitly requested by `--deploy
    # --healthcheck`, and — CIU-68(a) — turned on by the selection itself
    # whenever any stack declares a `stack:*:healthy|completed` requirement,
    # because that gate is the only thing that makes such a requirement
    # reliable across a phase boundary. Self-selecting: a run with no such
    # ref pays nothing. Computed HERE, after `rendered` exists, since the
    # answer is derived from the rendered selection.
    health_after_phase = "deploy" in actions and "healthcheck" in actions
    if "deploy" in actions and not health_after_phase:
        gate_ref = selection_stack_health_requirement(selection, rendered)
        if gate_ref is not None:
            health_after_phase = True
            _run_info(
                f"[S7.7] health gate enabled for this run: a selected stack "
                f"requires '{gate_ref}', which only the inter-phase health "
                "gate can make reliable (CIU-68)"
            )

    for action in actions:
        _run_info(f">>> action: {action}")
        if action == "render_toml":
            ac = action_render_toml(repo_root, profile, selection)
        elif action == "list_phases":
            ac = action_list_phases(profile.config)
        elif action == "list_profiles":
            ac = action_list_profiles(profile.config, json_output=args.json_output)
        elif action == "stop":
            refusal = _refuse_if_protected(profile.config, args, "stop")
            if refusal is not None:
                ac = refusal
            elif cli_profiles or cli_phases:
                # CIU-146: a narrowed down stops only the selected stacks.
                ac = action_stop(profile.config, repo_root=repo_root, selection=selection)
            else:
                # CIU-193: the root lets the bare form filter by ownership.
                ac = action_stop(profile.config, repo_root=repo_root)
        elif action == "clean":
            # CIU-191: `--clean --dry-run` prints the removal plan and removes
            # nothing, so the protected-instance gate has nothing to guard.
            refusal = (
                None if args.dry_run
                else _refuse_if_protected(profile.config, args, "clean")
            )
            ac = refusal if refusal is not None else action_clean(
                repo_root, profile, selection,
                ignore_errors=args.ignore_errors,
                vanilla=getattr(args, "vanilla", False),
                **({"plan_only": True} if args.dry_run else {}),
            )
            # CIU-205: an unrestricted, successful clean removed the data the
            # selection record protects, so the record goes with it.
            if (
                ac == 0 and not args.dry_run and not cli_profiles and not cli_phases
                and selection_record.clear(repo_root)
            ):
                info(f"[CIU-205] removed the selection record {selection_record.record_path(repo_root)}")
        elif action == "healthcheck":
            ac = action_healthcheck(repo_root, profile, selection)
        elif action == "preflight":
            ac = action_healthcheck_preflight(
                repo_root, profile, selection,
                strict=getattr(args, "strict", False),
            )
        elif action == "check":
            if rendered is None:
                rendered = render_selected_stacks(
                    repo_root, profile, selection,
                    ciu_context=profiles_pkg.render_ciu_context(profile, selection),
                )
            ac = action_check(
                repo_root, profile, selection, rendered,
                live=getattr(args, 'live', False),
                json_output=getattr(args, 'json_output', False),
            )
        elif action == "graph":
            if rendered is None:
                rendered = render_selected_stacks(
                    repo_root, profile, selection,
                    ciu_context=profiles_pkg.render_ciu_context(profile, selection),
                )
            ac = action_graph(
                repo_root, profile, selection, rendered,
                fmt=getattr(args, 'graph_format', 'mermaid'),
            )
        elif action == "deploy":
            ac = action_deploy(
                repo_root,
                profile,
                selection,
                mode_name=mode_name,
                dry_run=args.dry_run,
                ignore_errors=args.ignore_errors,
                health_after_phase=health_after_phase,
                update_cert_permission=args.update_cert_permission,
                rendered=rendered,
                no_preflight=getattr(args, 'no_preflight', False),
            )
        else:  # pragma: no cover — build_action_sequence only yields known names
            warn(f"unknown action: {action}")
            ac = 0

        if ac != 0:
            rc = ac
            if not args.ignore_errors:
                return rc

    return rc


def _other_actions_requested(args: argparse.Namespace) -> bool:
    """True when any explicit action was requested."""
    return any(
        (
            args.deploy,
            args.stop,
            args.clean,
            args.healthcheck,
            args.preflight,
            args.check,
            args.graph,
            args.render_toml,
            args.list_phases,
            args.list_profiles,
        )
    )


# ===========================================================================
# Test-facing helpers (kept stable for the v2 test suite)
# ===========================================================================


def filter_deployment_phases(
    deployment_phases: list[dict], selected_phase_keys: Optional[set[str]]
) -> list[dict]:
    """Filter phase dicts by selected phase keys (each dict has a 'key').

    ``None`` means unrestricted; an EMPTY set means no phases (S7.5 narrowing
    — a stacks-only profile selects zero phases, so falsy-checking the set
    would wrongly widen it back to all).
    """
    if selected_phase_keys is None:
        return deployment_phases
    return [p for p in deployment_phases if p.get("key") in selected_phase_keys]


def collect_bake_targets_from_selection(selection: list[dict]) -> list[str]:
    """Bake targets from a selection: final path component under applications/ or tools/."""
    targets: set[str] = set()
    for entry in selection:
        parts = Path(entry["path"]).parts
        if parts and parts[0] in {"applications", "tools"}:
            targets.add(parts[-1])
    return sorted(targets)


def collect_bake_targets_from_phases(phases: list[dict]) -> list[str]:
    """Bake targets from phase dicts (v1-shaped: {key, services:[{path, enabled}]})."""
    targets: set[str] = set()
    for phase in phases:
        for service in phase.get("services", []):
            if not service.get("enabled", True):
                continue
            path = service.get("path")
            if not path:
                continue
            parts = Path(path).parts
            if parts and parts[0] in {"applications", "tools"}:
                targets.add(parts[-1])
    return sorted(targets)


if __name__ == "__main__":
    raise SystemExit(main())
