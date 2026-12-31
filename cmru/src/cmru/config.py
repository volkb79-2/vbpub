"""Strict CMRU configuration readers.

There are exactly two configuration documents:

* ``cmru.toml`` lives in a product directory and owns that product's release,
  test, build and publication contract.
* ``cmru.orchestration.toml`` lives at a multi-product repository root and
  names only the product configurations it coordinates, their order, and
  estate cleanup policy.

The two formats intentionally do not overlap.  In particular, an orchestration
file cannot hide product commands and a product file cannot smuggle in an
estate-wide release order.  This makes a product directory portable to a fresh
repository root without an implicit dependency on a former monorepo root.
"""
from __future__ import annotations

import os
import sys
import re
import subprocess
import tomllib
import dataclasses
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import List, Mapping, Optional

from cmru import credential_handoff, exit_codes
from cmru.config_names import (
    CONFIG_FILENAMES,
    ORCHESTRATION_CONFIG_FILENAME,
    PROJECT_CONFIG_FILENAME,
)
from cmru.process_run import run_process
from cmru.version_config import deep_merge_versions, parse_versions_section


# ─── Config dataclasses (S2) ─────────────────────────────────────────────────

class LazyGhToken:
    """Placeholder for the ``gh`` login's token (``token_source = "gh"``, KI-94).

    Config load only validates ``token_source``; the token is fetched the first
    time a credential-bearing attribute is *read* (see :class:`ResolvesLazyTokens`),
    so ``status``/``dependencies``/``doctor`` and the tests that load the real
    estate config need no working ``gh`` login.  Truthy so ``token or None`` keeps it.
    """

    __slots__ = ()

    def resolve(self) -> str:
        return gh_token_cached()

    def __bool__(self) -> bool:
        return True

    def __repr__(self) -> str:
        return "<gh token (resolved lazily)>"


class ResolvesLazyTokens:
    """Mixin: reading a field that holds a :class:`LazyGhToken` yields the real token.

    ``object.__getattribute__(obj, name)`` (see :func:`raw_field`) returns the
    placeholder without triggering the ``gh`` lookup.
    """

    def __getattribute__(self, name):
        value = object.__getattribute__(self, name)
        if type(value) is LazyGhToken:
            return value.resolve()
        return value


def lazy_replace(obj, **changes):
    """``dataclasses.replace`` that keeps a lazy ``gh`` token lazy.

    Plain ``replace`` reads every field through ``getattr`` and would run ``gh``
    (this made ``cmru status`` need a login).  Unchanged fields are read raw.
    """
    kept = {
        f.name: object.__getattribute__(obj, f.name)
        for f in dataclasses.fields(obj) if f.init and f.name not in changes
    }
    return dataclasses.replace(obj, **kept, **changes)


def raw_field(obj: object, name: str):
    """Read a field without resolving a lazy ``gh`` token."""
    return object.__getattribute__(obj, name)


@dataclass(frozen=True)
class GitHubS2Config(ResolvesLazyTokens):
    owner: str
    repo: str
    owner_type: str          # "user" | "org"  (V03)
    token: Optional[str] = field(repr=False, compare=False)  # resolved repository baseline secret; never from committed config
    token_source: str = "cmru"  # "gh" | "cmru" (KI-94); mandatory in the committed [github] table


@dataclass(frozen=True)
class TargetsConfig:
    host: str                # "github" (v1); interface-backed (S11)
    registry: List[str]      # OCI registries to push to (S11.3)


@dataclass(frozen=True)
class VersionConfig:
    strategy: str            # "scm" | "file:<PATH>" | "counter"
    paths: List[str]         # paths to watch for change detection (S12.2)
    bump: str                # "conventional" | "patch"
    exclude_paths: List[str] = field(default_factory=list)  # never count as changes (KI-118)


@dataclass(frozen=True)
class InstallerWheel:
    """A bundled wheel entry in the [installer] config (§3.1)."""
    path: str                # glob inside release bundle, e.g. "vendor/cmru-*.whl"
    distribution: str        # pip distribution name, e.g. "cmru"


@dataclass(frozen=True)
class InstallerConfig:
    """[project.installer] — transactional installer config (§3.1).

    Replaces the retired [getsh] section (V-rule: surviving [getsh] key is exit 2).
    """
    install_dir_system: str          # system-scope root, e.g. "/opt/<name>"
    install_dir_user: str            # leaf under $XDG_DATA_HOME/<name>
    asset_suffix: str                # e.g. ".tar.xz"
    entrypoint: Optional[str]        # project adapter, relative to release root; may be absent
    required_commands: List[str]     # checked pre-network
    preserve: List[str]              # paths preserved under <root>/shared/
    manifest_name: str               # default "manifest.json"
    signature_name: str              # default "manifest.json.minisig"
    wheels: List[InstallerWheel]     # bundled wheels to install into venv
    # Project-relative ``.py`` fragments inlined into the rendered get.py at the
    # ``# @@EXTENSIONS@@`` marker (W1-CIU-ENROLL / decision O4). Existence is
    # checked at render time, not here.
    extensions: List[str] = field(default_factory=list)
    # minisign public key (base64). Empty = the project's releases are unsigned and get.py
    # says so; non-empty = get.py REQUIRES `minisign` and a valid signature (W1-INSTALLER, R2).
    manifest_pubkey: str = ""
    # Commands exposed as <root>/bin/<cmd> -> ../current/venv/bin/<cmd> (R8).
    launchers: List[str] = field(default_factory=list)
    # <root>/<stable_dir>/ mirrors the ACTIVE release's file set after every install/update/
    # rollback (a stack whose identity derives from its physical path needs one stable
    # folder). "" = none.
    stable_dir: str = ""
    # Commands written as shell stubs into <stable_dir> that exec the pinned
    # <root>/current/venv/bin/<cmd>. Needs ``stable_dir``.
    stub_launchers: List[str] = field(default_factory=list)
    # Wizard questions asked on install/update; answers land in <root>/shared/answers.toml.
    questions: List["InstallerQuestion"] = field(default_factory=list)


@dataclass(frozen=True)
class InstallerQuestion:
    """One ``[[project.installer.questions]]`` entry (the install/update wizard)."""
    id: str
    prompt: str
    type: str                                  # string | bool | choice | int
    default: Optional[object] = None
    choices: List[str] = field(default_factory=list)
    required: bool = True


_QUESTION_KEYS = ("id", "prompt", "type", "default", "choices", "required")
_QUESTION_TYPES = ("string", "bool", "choice", "int")
_QUESTION_ID = re.compile(r"[a-z][a-z0-9_]*")
# Names under <root> that the installer owns; a stable dir may not shadow them.
_STABLE_DIR_RESERVED = frozenset({"releases", "shared", "bin", "current", "state.json", "venv"})


def question_problems(questions: List[dict]) -> List[str]:
    """Grammar of ``[[project.installer.questions]]`` (plain dicts); [] when valid."""
    problems: List[str] = []
    seen: set = set()
    for index, q in enumerate(questions):
        where = f"questions[{index}]"
        unknown = sorted(set(q) - set(_QUESTION_KEYS))
        if unknown:
            problems.append(f"{where}: unknown keys {unknown}")
            continue
        qid = q.get("id")
        if not isinstance(qid, str) or not _QUESTION_ID.fullmatch(qid):
            problems.append(f"{where}.id must match {_QUESTION_ID.pattern}: {qid!r}")
            continue
        where = f"questions[{index}] ({qid})"
        if qid in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(qid)
        prompt = q.get("prompt")
        if (not isinstance(prompt, str) or not prompt.strip()
                or any(ch in prompt for ch in "\0\n\r")):
            problems.append(f"{where}.prompt must be a non-empty single line")
        kind = q.get("type")
        if kind not in _QUESTION_TYPES:
            problems.append(f"{where}.type must be one of {list(_QUESTION_TYPES)}: {kind!r}")
            continue
        choices = q.get("choices") or []
        if kind == "choice":
            if (not isinstance(choices, list) or not choices
                    or not all(isinstance(c, str) and c and not any(ch in c for ch in "\0\n\r")
                               for c in choices) or len(set(choices)) != len(choices)):
                problems.append(f"{where}.choices must be a non-empty list of distinct "
                                "single-line strings for a choice question")
                continue
        elif choices:
            problems.append(f"{where}.choices is only valid for a choice question")
        if "required" in q and not isinstance(q["required"], bool):
            problems.append(f"{where}.required must be true or false")
        default = q.get("default")
        if default is None:
            continue
        good = {
            "string": isinstance(default, str),
            "bool": isinstance(default, bool),
            "int": isinstance(default, int) and not isinstance(default, bool),
            "choice": isinstance(default, str) and default in choices,
        }[kind]
        if not good:
            problems.append(f"{where}.default does not fit type {kind!r}"
                            + (f" (one of {choices})" if kind == "choice" else ""))
    return problems


_INSTALLER_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_INSTALLER_COMMAND = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._+-]*")
_MINISIGN_PUBKEY = re.compile(r"[A-Za-z0-9+/]{56}")


def _relative_problem(value: str, what: str) -> Optional[str]:
    if (not value or value.startswith("/") or ".." in value.replace("\\", "/").split("/")
            or any(ch in value for ch in "\0\n\r")):
        return f"{what} must be a relative path without '..': {value!r}"
    return None


# An install root is removed/rewritten wholesale by the installer; these (and "/") are never
# acceptable as `install_dir_system`, however the path is spelled.
_SYSTEM_ROOT_DIRS = frozenset({"usr", "etc", "bin", "sbin", "lib", "var", "boot", "home"})


def _normalises_to_root(value: str) -> bool:
    """True when a relative `value` collapses to the root itself (``.``, ``a/..``)."""
    import posixpath
    return posixpath.normpath(value) == "."


def _stable_dir_problems(
    stable_dir: str, stub_launchers: List[str], launchers: List[str], has_wheels: bool,
) -> List[str]:
    """Grammar of ``stable_dir`` / ``stub_launchers``. Whether a stub names a console script
    of a configured wheel is only knowable at build time (the installer checks the release
    venv then); here it must be a declared launcher, or a wheel must be configured."""
    problems: List[str] = []
    if stable_dir:
        if not _INSTALLER_SAFE_NAME.fullmatch(stable_dir):
            problems.append("stable_dir must be one relative path component (letters, digits, "
                            f"'.', '_', '-'; no '/'): {stable_dir!r}")
        elif stable_dir in _STABLE_DIR_RESERVED:
            problems.append(f"stable_dir {stable_dir!r} is a name the installer owns under "
                            f"the install root ({sorted(_STABLE_DIR_RESERVED)})")
    elif stub_launchers:
        problems.append("stub_launchers need stable_dir (the stubs live in it)")
    seen: set = set()
    for command in stub_launchers:
        if not _INSTALLER_COMMAND.fullmatch(command):
            problems.append(f"stub_launchers entry is not a plain command name: {command!r}")
        elif command in seen:
            problems.append(f"stub_launchers entry listed twice: {command!r}")
        elif command not in launchers and not has_wheels:
            problems.append(f"stub_launchers entry {command!r} is neither in launchers nor "
                            "a console script of a configured wheel (no wheels configured)")
        seen.add(command)
    return problems


def installer_problems(
    *,
    install_dir_system: str,
    install_dir_user: str,
    asset_suffix: str,
    entrypoint: str,
    manifest_name: str,
    signature_name: str,
    required_commands: List[str],
    preserve: List[str],
    wheels: List[tuple],
    launchers: List[str],
    manifest_pubkey: str,
    stable_dir: str = "",
    stub_launchers: Optional[List[str]] = None,
    questions: Optional[List[dict]] = None,
) -> List[str]:
    """Grammar of the values that get.py bakes into code (INS-13 / R11); [] when valid."""
    problems: List[str] = []
    problems.extend(_stable_dir_problems(
        stable_dir, list(stub_launchers or []), launchers, bool(wheels)))
    problems.extend(question_problems(list(questions or [])))
    if (not install_dir_system.startswith("/") or ".." in install_dir_system.split("/")
            or any(ch in install_dir_system for ch in "\0\n\r")):
        problems.append(f"install_dir_system must be an absolute path without '..': "
                        f"{install_dir_system!r}")
    else:
        import posixpath
        parts = [p for p in install_dir_system.split("/") if p not in ("", ".")]
        if (posixpath.normpath(install_dir_system) != install_dir_system
                or install_dir_system.startswith("//")):
            problems.append(f"install_dir_system must be a normalised path (no '//', '.' "
                            f"or trailing '/'): {install_dir_system!r}")
        elif len(parts) < 2 or (len(parts) == 1 and parts[0] in _SYSTEM_ROOT_DIRS):
            problems.append(f"install_dir_system {install_dir_system!r} is the filesystem "
                            "root, a top-level directory or a system directory; use a "
                            "dedicated directory with at least two components "
                            "(e.g. /opt/<name>)")
    problem = _relative_problem(install_dir_user, "install_dir_user")
    if problem:
        problems.append(problem)
    elif _normalises_to_root(install_dir_user):
        problems.append(f"install_dir_user must name a sub-directory, not the data "
                        f"directory itself: {install_dir_user!r}")
    if asset_suffix != ".tar.xz":
        problems.append(f"asset_suffix must be '.tar.xz' (the installer reads xz tarballs): "
                        f"{asset_suffix!r}")
    if entrypoint:
        problem = _relative_problem(entrypoint, "entrypoint")
        if problem:
            problems.append(problem)
    for label, name in (("manifest_name", manifest_name), ("signature_name", signature_name)):
        if not _INSTALLER_SAFE_NAME.fullmatch(name):
            problems.append(f"{label} must be a plain file name: {name!r}")
    for command in required_commands:
        if not _INSTALLER_COMMAND.fullmatch(command):
            problems.append(f"required_commands entry is not a plain command name: {command!r}")
    for path in preserve:
        problem = _relative_problem(path, "preserve entry")
        if problem:
            problems.append(problem)
        elif _normalises_to_root(path):
            problems.append(f"preserve entry {path!r} names the release root itself, not "
                            "a path inside it")
    for glob_path, distribution in wheels:
        problem = _relative_problem(glob_path, "wheels.path")
        if problem:
            problems.append(problem)
        if not _INSTALLER_SAFE_NAME.fullmatch(distribution):
            problems.append(f"wheels.distribution is not a plain name: {distribution!r}")
    for launcher in launchers:
        if not _INSTALLER_COMMAND.fullmatch(launcher):
            problems.append(f"launchers entry is not a plain command name: {launcher!r}")
    if launchers and not wheels:
        problems.append("launchers need at least one [[project.installer.wheels]] entry "
                        "(they point into the release venv)")
    if manifest_pubkey and not _MINISIGN_PUBKEY.fullmatch(manifest_pubkey):
        problems.append("manifest_pubkey must be a minisign public key in base64 "
                        "(56 characters, as printed by `minisign -G` / in the .pub file's "
                        "second line)")
    return problems


@dataclass(frozen=True)
class VariantConfig:
    """A named per-interpreter artifact variant (S-REL.6).

    Multi-variant bundle/tarball projects publish N variants under ONE release tag as
    distinct assets named ``<tag>-<name><suffix>`` (e.g. a version-locked ``py39`` and
    ``py311`` bundle). The operator selects one at install time (get.py ``--variant``).
    An empty variant list ⇒ today's exact single-asset behaviour.
    """
    name: str                    # variant id, used verbatim in the asset filename
    build_arg: Optional[str]     # per-variant build arg the project's build step consumes
    label: Optional[str]         # human description shown by the installer's variant prompt


@dataclass(frozen=True)
class ToolDependency:
    """A first-party artifact this project's OWN tests/tooling consume (S15).

    Distinct from ``[orchestration.project.<id>].depends_on``: that graph is release
    ORDER (S2.2a) and cannot express this edge without creating a cycle. A tool
    dependency is reported by ``cmru dependencies`` but explicitly EXCLUDED from
    ``project_order`` validation (dependencies.py) -- see S15.2.
    """
    project: str   # first-party project in this estate that produces the artifact
    version: str   # the pinned version
    path: str      # project-relative path to the vendored artifact
    sha256: str    # recorded digest of the vendored bytes (lowercase hex)


@dataclass(frozen=True)
@dataclass(frozen=True)
class VendoredProvider:
    """A first-party provider whose wheel is vendored UNPINNED at build time (KI-249).

    Unlike ``ToolDependency`` (an exact ``version`` + ``sha256`` pin), this names the
    provider project whose published release is whatever the bundle build fetched
    last; the exact vendored version is recorded in the bundle manifest at build time
    so the next release plan can see that the provider moved.
    """
    project: str       # first-party project in this estate whose release is vendored
    distribution: str  # wheel distribution name inside the bundle


@dataclass(frozen=True)
class ProjectS2Config:
    name: str
    template_revision: Optional[int]
    prefix: str              # git tag prefix, e.g. "tls-edge-v"
    artifacts: List[str]     # complete declared output inventory
    scm_dist: Optional[str]  # python dist name (wheel type only)
    version: Optional[VersionConfig]
    installer: Optional[InstallerConfig]
    steps: Mapping[str, list]
    # Source-first release history defaults to this project-relative document.
    # ``[project.release] changelog = false`` is the explicit opt-out.
    changelog: Optional[str] = "CHANGES.md"
    variants: List[VariantConfig] = field(default_factory=list)  # empty ⇒ single-asset (S-REL.6)
    # First-party artifacts this project's tests/tooling consume (S15). Empty ⇒ no
    # declared tool dependency (today's behaviour, unchanged).
    tool_dependencies: List[ToolDependency] = field(default_factory=list)
    # Unpinned first-party providers vendored into the bundle at build time (KI-249).
    vendored: List[VendoredProvider] = field(default_factory=list)
    # Project-relative nested wheel pyproject.toml files whose first-party
    # requirements the dependency preflight also checks (KI-83).
    wheel_pyprojects: List[str] = field(default_factory=list)
    description: str = ""
    project_root: Optional[Path] = None
    env: Mapping[str, str] = field(default_factory=dict)
    build_metadata: Mapping[str, str] = field(default_factory=dict)
    artifact_dirs: List[str] = field(default_factory=list)
    evidence_paths: List[str] = field(default_factory=list)
    build_step: str = ""
    record_step: str = ""  # optional rigor-record step (C-1); empty = inert
    runtime_kind: str = "none"
    versions: Mapping[str, object] = field(default_factory=dict)
    auto_install: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    remote_rollout: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class OrchestrationConfig:
    project_order: List[str]
    default_steps: List[str]
    execution_mode: str
    project_configs: Mapping[str, Path] = field(default_factory=dict)
    dependencies: Mapping[str, List[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class CleanupS2Config:
    max_age_days: Optional[int]
    release_tag_prefixes: List[str] = field(default_factory=list)
    keep_release_tags: List[str] = field(default_factory=list)
    ghcr_packages: List[str] = field(default_factory=list)
    ghcr_delete_packages: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class ForgeConfig:
    """Parsed cmru.toml (S2 schema).

    ``github`` and ``targets`` are Optional (E2′): a resolve-only config (a
    project's ``cmru.toml`` or an orchestration root used only for
    ``cmru versions``) may omit both tables together. A verb that needs forge
    or registry facts fails closed before reaching them, naming the missing
    table; nothing synthesizes a default.
    """
    github: Optional[GitHubS2Config]
    targets: Optional[TargetsConfig]
    orchestration: Optional[OrchestrationConfig]
    cleanup: Optional[CleanupS2Config]
    projects: Mapping[str, ProjectS2Config]
    repo_root: Path          # directory containing the config file
    env: Mapping[str, str] = field(default_factory=dict)
    project_tokens: Mapping[str, str] = field(default_factory=dict)
    versions: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class InvocationContext:
    """The selected config and the implicit scope for one CLI invocation."""

    config_path: Path
    config_kind: str
    cmru_root: Path
    project_name: Optional[str]
    scope: str
    source_git_root: Optional[Path] = None
    git_common_dir: Optional[Path] = None
    worktree_path: Optional[Path] = None
    physical_source_git_root: Optional[Path] = None
    physical_worktree_path: Optional[Path] = None
    config_reference_path: Optional[Path] = None


def _git_scope(path: Path) -> dict[str, Optional[Path]]:
    """Return shared Git-family facts when a selected project is in Git.

    A CMRU root is allowed to be a plain orchestration directory above several
    independent repositories.  The absence of Git at that orchestration root
    is therefore not an error; each selected project supplies its own family.
    """
    candidate = path.resolve()
    # Let Git decide whether this is a repository (REL-11). Walking parents for
    # any ``.git`` entry mistook a stray empty ``/tmp/.git`` for a repository
    # and then hard-failed every project below it.
    # GIT_* (GIT_DIR, GIT_WORK_TREE, ...) leaks in from hook contexts and would
    # turn any directory into "the" repository; the probe must not inherit it.
    probe_env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    probe_env["LC_ALL"] = "C"
    try:
        probe = run_process(
            ["git", "-C", str(candidate), "rev-parse", "--show-toplevel"],
            capture=True, text=True, check=False, env=probe_env,
        )
    except OSError as exc:
        # No git binary: outside any repository that is the old "no Git here"
        # answer; inside one it is a real failure.
        if not any((directory / ".git").exists() for directory in (candidate, *candidate.parents)):
            return {}
        raise ValueError(f"could not resolve Git context for CMRU project {path}: {exc}") from exc
    if probe.returncode != 0:
        if "not a git repository" in probe.stderr.lower():
            return {}
        # Git aborts (instead of walking on) at an unparseable ``.git`` FILE. One in
        # a parent directory is a stray, not this project's repository; one in the
        # project's own directory is a genuinely broken checkout and stays an error.
        stray = re.search(r"invalid gitfile format: (.+)", probe.stderr)
        if stray and Path(stray.group(1).strip()).parent != candidate:
            return {}
        raise ValueError(
            f"could not resolve Git context for CMRU project {path}: {probe.stderr.strip()}"
        )
    try:
        try:
            import worktree
        except ModuleNotFoundError:
            import sys
            library_src = Path(__file__).resolve().parents[3] / "libraries" / "worktree" / "src"
            if not library_src.is_dir():
                raise RuntimeError("shared worktree library is unavailable")
            sys.path.insert(0, str(library_src))
            import worktree
        top, common, _branch, _head = worktree.discover_git_context(path)
    except Exception as exc:
        raise ValueError(f"could not resolve Git context for CMRU project {path}: {exc}") from exc
    return {
        "source_git_root": top,
        "git_common_dir": common,
        "worktree_path": top,
        "physical_source_git_root": top,
        "physical_worktree_path": top,
    }


# ─── Parsing ─────────────────────────────────────────────────────────────────

def _require(d: dict, key: str, section: str) -> object:
    val = d.get(key)
    if val is None:
        _error(f"{section}.{key} is required")
    return val


# Config paths already warned about the deprecated orchestration.default_projects.
_DEFAULT_PROJECTS_WARNED: set[str] = set()


def _error(message: str) -> "None":
    from cmru.cli_support import write_config_diagnostic

    write_config_diagnostic(message)
    raise SystemExit(exit_codes.CONFIG_ERROR)


def _parse_versions(raw: object, where: str, *, allow_partial: bool = False) -> dict:
    try:
        return parse_versions_section(raw, where, allow_partial=allow_partial)
    except ValueError as exc:
        _error(str(exc))


def _reject_unknown(raw: dict, known: set[str], where: str) -> None:
    unknown = sorted(set(raw) - known)
    if unknown:
        _error(f"{where}: unknown keys {unknown}")


def _require_table(raw: dict, key: str, where: str) -> dict:
    value = _require(raw, key, where)
    if not isinstance(value, dict):
        _error(f"{where}.{key} must be a table")
    return value


def _string_list(value: object, where: str) -> List[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        _error(f"{where} must be a list of non-empty strings")
    return list(value)


def _project_relative_paths(
    value: object, where: str, project_root: Path,
) -> List[str]:
    """Parse project paths without allowing escapes or symlink hops.

    Evidence is commonly generated by a gate, so a declared path may be absent
    while configuration is loaded. Existing path components are still checked;
    the transaction repeats this check against the isolated source worktree.
    """
    paths = _string_list(value, where)
    result: List[str] = []
    seen: List[Path] = []
    for raw_path in paths:
        candidate = Path(raw_path)
        if candidate.is_absolute() or ".." in candidate.parts or candidate == Path("."):
            _error(f"{where} must contain project-relative paths without '..' or '.'")
        for previous in seen:
            if candidate == previous:
                _error(f"{where} must not contain duplicate or overlapping paths")
            if candidate in previous.parents:
                _error(f"{where} must not contain duplicate or overlapping paths")
            if previous in candidate.parents:
                _error(f"{where} must not contain duplicate or overlapping paths")
        seen.append(candidate)
        current = project_root
        for part in candidate.parts:
            current = current / part
            if current.is_symlink():
                _error(f"{where} path is or crosses a symlink: {raw_path!r}")
        result.append(raw_path)
    return result


def _parse_version(raw: dict, project_name: str) -> VersionConfig:
    where = f"project.{project_name}.version"
    _reject_unknown(
        raw, {"strategy", "bump", "paths", "exclude_paths", "base_version", "file"}, where,
    )
    strategy = str(_require(raw, "strategy", where)).strip()
    if not (
        strategy in {"scm", "counter", "none"}
        or strategy.startswith("file:") and len(strategy) > len("file:")
        or strategy.startswith("external:") and len(strategy) > len("external:")
    ):
        _error(
            f"{where}.strategy must be scm, counter, none, "
            "file:<PATH>, or external:<ENV_VAR>"
        )
    bump_value = _require(raw, "bump", where)
    if not isinstance(bump_value, str) or not bump_value.strip():
        _error(f"{where}.bump must be a non-empty string")
    bump = bump_value.strip()
    if bump not in ("conventional", "patch"):
        _error(f"{where}.bump must be 'conventional' or 'patch'")
    paths = raw.get("paths") or []
    if not isinstance(paths, list):
        _error(f"{where}.paths must be a list")
    excludes = _version_exclude_paths(raw.get("exclude_paths"), paths, where)
    return VersionConfig(
        strategy=strategy, paths=[str(p) for p in paths], bump=bump,
        exclude_paths=excludes,
    )


def _parse_record_step(release: dict, steps: Mapping[str, object], build_step: str) -> str:
    """Validate the optional ``[project.release].record_step`` (rigor C-1).

    The step runs after the artifact build and before ``push``; it must be its own
    declared step (never the publishing step, the build step or a gate step) and needs
    a Git tag to bind to. Absent (the default) the feature is inert."""
    if "record_step" not in release:
        return ""
    value = release["record_step"]
    if not isinstance(value, str) or not value.strip():
        _error("project.release.record_step must be a non-empty step name")
    name = value.strip()
    if name not in steps:
        _error(f"project.release.record_step={name!r} is not declared in [steps]")
    if name in {"push", "run-tests", "prepare", build_step}:
        _error(
            f"project.release.record_step={name!r} is refused: it must be a separate step, "
            "not the push, gate, prepare or build step"
        )
    if release["git_tag"] is not True:
        _error("project.release.record_step requires git_tag = true (the record binds to the tag)")
    return name


def _version_exclude_paths(value: object, paths: list, where: str) -> List[str]:
    """Validate ``version.exclude_paths`` (KI-118, C-3): project-relative subtrees
    or globs that never count as project changes. An exclude equal to, or
    covering, an explicit ``paths`` entry is ambiguous and refused."""
    if value is None:
        return []
    excludes = _string_list(value, f"{where}.exclude_paths")
    watched = [Path(str(path)) for path in paths]
    for entry in excludes:
        candidate = Path(entry)
        if candidate.is_absolute() or ".." in candidate.parts or candidate == Path("."):
            _error(f"{where}.exclude_paths must contain project-relative paths without '..' or '.'")
        for watch in watched:
            if candidate == watch or candidate in watch.parents:
                _error(
                    f"{where}.exclude_paths entry {entry!r} removes the explicit watch "
                    f"path {str(watch)!r}: ambiguous"
                )
    return [entry.rstrip("/") for entry in excludes]


_VALID_ARTIFACTS = {"wheel", "tarball", "oci-image", "bundle"}


def _parse_artifacts(name: str, raw: dict) -> List[str]:
    """Read the canonical project artifact inventory.

    ``artifact`` is retired with the strict S2 contract. Artifact names describe
    released outputs; they never synthesize commands or select an implicit runner.
    """
    items = _require(raw, "artifacts", f"project.{name}")
    if not isinstance(items, list):
        _error(f"project.{name}.artifacts must be a list")
    artifacts = [str(i).strip() for i in items if str(i).strip()]
    if not artifacts:
        _error(f"project.{name}.artifacts must not be empty")
    unknown = [a for a in artifacts if a not in _VALID_ARTIFACTS]
    if unknown:
        _error(f"project.{name}.artifacts: unknown {unknown}; valid: {sorted(_VALID_ARTIFACTS)}")
    return artifacts


def _parse_rollout_destinations(
    name: str, raw: dict, table: str, artifacts: List[str],
) -> Mapping[str, tuple[str, ...]]:
    """Strict project-local post-transaction destinations; empty means disabled."""
    if table not in raw:
        return {}
    value = raw[table]
    where = f"project.{name}.{table}"
    if not isinstance(value, dict):
        _error(f"{where} must be a table")
    _reject_unknown(value, {"after_build", "after_release"}, where)
    if "bundle" in artifacts:
        _error(f"{where}: bundle artifact is not supported for destinations {value!r}")
    if table == "auto_install" and artifacts != ["wheel"]:
        _error(f"{where}: venv: destination {value!r} requires a wheel-only artifact declaration")
    scheme = "venv" if table == "auto_install" else "dc-rollout"
    parsed: dict[str, tuple[str, ...]] = {}
    for boundary in ("after_build", "after_release"):
        entries = _string_list(value.get(boundary, []), f"{where}.{boundary}")
        if len(entries) > 1:
            _error(f"{where}.{boundary}: at most one destination is allowed: {entries}")
        for destination in entries:
            prefix = f"{scheme}:"
            path = destination[len(prefix):] if destination.startswith(prefix) else ""
            if not path or not Path(path).is_absolute() or any(ch in path for ch in "\0\n\r"):
                _error(f"{where}.{boundary}: invalid destination {destination!r}; expected {scheme}:<absolute path>")
        parsed[boundary] = tuple(entries)
    return parsed


def _parse_installer(name: str, raw: dict) -> InstallerConfig:
    """Parse [project.installer] — fail-fast, unknown keys rejected (V09)."""
    _KNOWN_INSTALLER_KEYS = {
        "install_dir_system", "install_dir_user", "asset_suffix", "entrypoint",
        "required_commands", "preserve", "manifest_name", "signature_name", "wheels",
        "extensions", "manifest_pubkey", "launchers", "stable_dir", "stub_launchers",
        "questions",
    }
    unknown = [k for k in raw if k not in _KNOWN_INSTALLER_KEYS]
    if unknown:
        _error(f"project.{name}.installer: unknown keys {sorted(unknown)} (V09)")

    install_dir_system = str(
        _require(raw, "install_dir_system", f"project.{name}.installer")
    )
    install_dir_user = str(
        _require(raw, "install_dir_user", f"project.{name}.installer")
    )
    asset_suffix = str(raw.get("asset_suffix") or ".tar.xz")
    entrypoint: Optional[str] = raw.get("entrypoint") or None
    if entrypoint is not None:
        entrypoint = str(entrypoint)

    required_commands_raw = raw.get("required_commands") or []
    if not isinstance(required_commands_raw, list):
        _error(f"project.{name}.installer.required_commands must be a list")
    required_commands = [str(c) for c in required_commands_raw]

    preserve_raw = raw.get("preserve") or []
    if not isinstance(preserve_raw, list):
        _error(f"project.{name}.installer.preserve must be a list")
    preserve = [str(p) for p in preserve_raw]

    manifest_name = str(raw.get("manifest_name") or "manifest.json")
    signature_name = str(raw.get("signature_name") or "manifest.json.minisig")

    wheels_raw = raw.get("wheels") or []
    if not isinstance(wheels_raw, list):
        _error(f"project.{name}.installer.wheels must be an array of tables")
    wheels: List[InstallerWheel] = []
    _KNOWN_WHEEL_KEYS = {"path", "distribution"}
    for i, w in enumerate(wheels_raw):
        if not isinstance(w, dict):
            _error(f"project.{name}.installer.wheels[{i}] must be a table")
        unknown_w = [k for k in w if k not in _KNOWN_WHEEL_KEYS]
        if unknown_w:
            _error(
                f"project.{name}.installer.wheels[{i}]: "
                f"unknown keys {sorted(unknown_w)} (V09)"
            )
        wpath = str(_require(w, "path", f"project.{name}.installer.wheels[{i}]"))
        wdist = str(_require(w, "distribution", f"project.{name}.installer.wheels[{i}]"))
        wheels.append(InstallerWheel(path=wpath, distribution=wdist))

    extensions = _parse_installer_extensions(name, raw.get("extensions"))

    manifest_pubkey = raw.get("manifest_pubkey", "")
    if not isinstance(manifest_pubkey, str):
        _error(f"project.{name}.installer.manifest_pubkey must be a string")
    launchers_raw = raw.get("launchers") or []
    if not isinstance(launchers_raw, list) or not all(isinstance(c, str) for c in launchers_raw):
        _error(f"project.{name}.installer.launchers must be a list of command names")
    launchers = [str(c) for c in launchers_raw]

    stable_dir = raw.get("stable_dir", "")
    if not isinstance(stable_dir, str):
        _error(f"project.{name}.installer.stable_dir must be a string")
    stub_raw = raw.get("stub_launchers") or []
    if not isinstance(stub_raw, list) or not all(isinstance(c, str) for c in stub_raw):
        _error(f"project.{name}.installer.stub_launchers must be a list of command names")
    stub_launchers = [str(c) for c in stub_raw]
    questions_raw = raw.get("questions") or []
    if not isinstance(questions_raw, list) or not all(isinstance(q, dict) for q in questions_raw):
        _error(f"project.{name}.installer.questions must be an array of tables")
    question_dicts = [dict(q) for q in questions_raw]

    problems = installer_problems(
        install_dir_system=install_dir_system, install_dir_user=install_dir_user,
        asset_suffix=asset_suffix, entrypoint=entrypoint or "",
        manifest_name=manifest_name, signature_name=signature_name,
        required_commands=required_commands, preserve=preserve,
        wheels=[(w.path, w.distribution) for w in wheels],
        launchers=launchers, manifest_pubkey=manifest_pubkey,
        stable_dir=stable_dir, stub_launchers=stub_launchers, questions=question_dicts,
    )
    if problems:
        _error(f"project.{name}.installer: {problems[0]}")
    questions = [
        InstallerQuestion(
            id=q["id"], prompt=q["prompt"], type=q["type"], default=q.get("default"),
            choices=list(q.get("choices") or []), required=q.get("required", True),
        )
        for q in question_dicts
    ]

    return InstallerConfig(
        install_dir_system=install_dir_system,
        install_dir_user=install_dir_user,
        asset_suffix=asset_suffix,
        entrypoint=entrypoint,
        required_commands=required_commands,
        preserve=preserve,
        manifest_name=manifest_name,
        signature_name=signature_name,
        wheels=wheels,
        extensions=extensions,
        manifest_pubkey=manifest_pubkey,
        launchers=launchers,
        stable_dir=stable_dir,
        stub_launchers=stub_launchers,
        questions=questions,
    )


def _parse_installer_extensions(name: str, raw: object) -> List[str]:
    """Validate ``[project.installer] extensions`` — project-relative ``.py`` paths."""
    where = f"project.{name}.installer.extensions"
    if raw is None:
        return []
    if not isinstance(raw, list):
        _error(f"{where} must be a list of project-relative .py paths")
    extensions: List[str] = []
    for i, item in enumerate(raw):
        if not isinstance(item, str) or not item.strip():
            _error(f"{where}[{i}] must be a non-empty string")
        rel = item.strip()
        candidate = Path(rel)
        if candidate.is_absolute() or rel.startswith(("/", "\\")):
            _error(f"{where}[{i}] must be project-relative, not absolute: {rel!r}")
        if ".." in candidate.parts or ".." in rel.replace("\\", "/").split("/"):
            _error(f"{where}[{i}] must stay inside the project directory (no '..'): {rel!r}")
        if not rel.endswith(".py"):
            _error(f"{where}[{i}] must end in .py: {rel!r}")
        if rel in extensions:
            _error(f"{where}[{i}] duplicates an earlier entry: {rel!r}")
        extensions.append(rel)
    return extensions


# A variant name is used verbatim inside a release-asset filename, so keep it to a
# filesystem/URL-safe token (letters, digits, dot, dash, underscore) — V22.
_VARIANT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _parse_variants(name: str, raw: dict) -> List[VariantConfig]:
    """Parse ``[[project.variants]]`` — fail-fast, unknown keys rejected (V09/V22).

    Returns [] when no variants are declared (the single-asset path). Each variant needs a
    unique, filename-safe ``name``; ``build_arg`` and ``label`` are optional.
    """
    items = raw.get("variants")
    if items is None:
        return []
    if not isinstance(items, list):
        _error(f"project.{name}.variants must be an array of tables")

    _KNOWN_VARIANT_KEYS = {"name", "build_arg", "label"}
    variants: List[VariantConfig] = []
    seen: set[str] = set()
    for i, v in enumerate(items):
        if not isinstance(v, dict):
            _error(f"project.{name}.variants[{i}] must be a table")
        unknown = [k for k in v if k not in _KNOWN_VARIANT_KEYS]
        if unknown:
            _error(f"project.{name}.variants[{i}]: unknown keys {sorted(unknown)} (V09)")
        vname = str(_require(v, "name", f"project.{name}.variants[{i}]"))
        if not _VARIANT_NAME_RE.match(vname):
            _error(
                f"project.{name}.variants[{i}].name {vname!r} is invalid (V22): "
                "use only letters, digits, '.', '-', '_' (it goes into the asset filename)"
            )
        if vname in seen:
            _error(f"project.{name}.variants: duplicate name {vname!r} (V22)")
        seen.add(vname)
        build_arg = v.get("build_arg")
        label = v.get("label")
        variants.append(VariantConfig(
            name=vname,
            build_arg=str(build_arg) if build_arg is not None else None,
            label=str(label) if label is not None else None,
        ))
    return variants


# A recorded digest is always the lowercase hex sha256 of the vendored bytes -- never
# a filename or version string (S15.1); reject anything that is not exactly that shape
# as early as possible, rather than let a malformed value reach verification later.
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_KNOWN_TOOL_DEPENDENCY_KEYS = {"project", "version", "path", "sha256"}
_KNOWN_VENDORED_KEYS = {"project", "distribution"}


def _parse_vendored(name: str, raw: dict) -> List[VendoredProvider]:
    """Parse ``[[project.vendored]]`` -- fail-fast, unknown keys rejected (KI-249)."""
    items = raw.get("vendored")
    if items is None:
        return []
    if not isinstance(items, list):
        _error(f"project.{name}.vendored must be an array of tables")
    declarations: List[VendoredProvider] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        where = f"project.{name}.vendored[{index}]"
        if not isinstance(item, dict):
            _error(f"{where} must be a table")
        unknown = sorted(set(item) - _KNOWN_VENDORED_KEYS)
        if unknown:
            _error(f"{where}: unknown keys {unknown} (V09)")
        provider = _require(item, "project", where)
        distribution = _require(item, "distribution", where)
        if not isinstance(provider, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", provider):
            _error(f"{where}.project must be a lowercase project identifier")
        if provider == name:
            _error(f"{where}: project {name!r} may not declare a vendored provider on itself")
        if (
            not isinstance(distribution, str)
            or not distribution.strip()
            or any(ch in distribution for ch in "\0\n\r")
        ):
            _error(f"{where}.distribution must be a non-empty single-line string")
        if provider in seen:
            _error(
                f"project.{name}.vendored: duplicate declaration for project {provider!r}"
            )
        seen.add(provider)
        declarations.append(
            VendoredProvider(project=provider, distribution=distribution.strip())
        )
    return declarations


def _parse_wheel_pyprojects(name: str, raw: dict) -> List[str]:
    """Parse ``project.wheel_pyprojects``: project-relative nested pyproject paths."""
    items = raw.get("wheel_pyprojects")
    if items is None:
        return []
    if not isinstance(items, list):
        _error(f"project.{name}.wheel_pyprojects must be an array of strings")
    paths: List[str] = []
    for index, item in enumerate(items):
        where = f"project.{name}.wheel_pyprojects[{index}]"
        if not isinstance(item, str) or not item.strip():
            _error(f"{where} must be a non-empty string")
        candidate = Path(item.strip())
        if (
            candidate.is_absolute()
            or ".." in candidate.parts
            or candidate.name != "pyproject.toml"
        ):
            _error(f"{where} must be a project-relative path to a pyproject.toml")
        normalised = candidate.as_posix()
        if normalised in paths:
            _error(f"project.{name}.wheel_pyprojects lists {normalised!r} twice")
        paths.append(normalised)
    return paths


def _parse_tool_dependencies(name: str, raw: dict) -> List[ToolDependency]:
    """Parse ``[[project.tool_dependencies]]`` -- fail-fast, unknown keys rejected (S15.1).

    This is purely syntactic/structural validation local to ONE project document (a
    project stays portable to a fresh repository root, S2's own design constraint) --
    it cannot know whether ``project`` names a REAL sibling project in this estate. That
    cross-project check (like the analogous one for ``depends_on``) lives in
    ``dependencies.py``'s ``build_report``, which sees every loaded project at once.
    """
    items = raw.get("tool_dependencies")
    if items is None:
        return []
    if not isinstance(items, list):
        _error(f"project.{name}.tool_dependencies must be an array of tables")

    dependencies: List[ToolDependency] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        where = f"project.{name}.tool_dependencies[{index}]"
        if not isinstance(item, dict):
            _error(f"{where} must be a table")
        unknown = sorted(set(item) - _KNOWN_TOOL_DEPENDENCY_KEYS)
        if unknown:
            _error(f"{where}: unknown keys {unknown} (V09)")

        dep_project = _require(item, "project", where)
        version = _require(item, "version", where)
        path = _require(item, "path", where)
        sha256_value = _require(item, "sha256", where)

        if not isinstance(dep_project, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", dep_project):
            _error(f"{where}.project must be a lowercase project identifier")
        if dep_project == name:
            _error(f"{where}: project {name!r} may not declare a tool dependency on itself")
        if not isinstance(version, str) or not version.strip():
            _error(f"{where}.version must be a non-empty string")
        if not isinstance(path, str) or not path.strip():
            _error(f"{where}.path must be a non-empty string")
        # Normalise BEFORE validating: the validated string MUST be the exact
        # string that gets stored and later used as `project_root / path`.
        # Validating the raw (unstripped) value while storing the stripped one
        # let a leading-space absolute path (e.g. " /etc/passwd") slip past
        # `is_absolute()` -- Path(" /etc/passwd") does not start with "/", so it
        # reads as relative -- while the STORED, stripped value ("/etc/passwd")
        # is genuinely absolute, and `project_root / "/etc/passwd"` discards
        # project_root entirely (Path.__truediv__ with an absolute right-hand
        # side). Same family as B1: validate one string, store another.
        path = path.strip()
        candidate = Path(path)
        if candidate.is_absolute() or ".." in candidate.parts or candidate.name in ("", "."):
            _error(
                f"{where}.path must be a project-relative path that does not escape the "
                "project root"
            )
        if not isinstance(sha256_value, str) or not _SHA256_RE.fullmatch(sha256_value.lower()):
            _error(f"{where}.sha256 must be a 64-character lowercase hex sha256 digest")
        if dep_project in seen:
            _error(
                f"project.{name}.tool_dependencies: duplicate declaration for project "
                f"{dep_project!r}"
            )
        seen.add(dep_project)
        dependencies.append(
            ToolDependency(
                project=dep_project, version=version.strip(), path=path,
                sha256=sha256_value.lower(),
            )
        )
    return dependencies


def _read_toml(path: Path, expected_name: str) -> dict:
    if path.name != expected_name:
        _error(f"expected {expected_name}, got {path.name}")
    if not path.is_file():
        _error(f"config file not found: {path}")
    try:
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        _error(f"{path}: invalid TOML ({exc})")
    except OSError as exc:
        _error(f"{path}: cannot read configuration ({exc})")
    if not isinstance(raw, dict):
        _error(f"{path}: TOML document must be a table")
    return raw


_ENV_REFERENCE_RE = re.compile(r"^\$\{([A-Z_][A-Z0-9_]*)(?::-([^{}]*))?\}$")


def _expand_env_reference(value: str, where: str, key: str) -> str:
    """Expand a single ``${NAME}`` / ``${NAME:-default}`` reference (the WHOLE
    value — references inside larger strings are left literal).

    Declared-config ergonomics for values that are host-shaped (a cgroup
    slice a devcontainer names via an ambient var, an image tag pinned per
    host): the TOML file stays the single source of WHAT is configured and
    may REFERENCE the environment, but resolution happens once, at load
    time, loudly — an unset ``${NAME}`` with no ``:-default`` is a load
    error naming the key, never a silent empty. Expansion happens once at load;
    the expanded value is what every resolver/step thereafter sees.
    """
    match = _ENV_REFERENCE_RE.fullmatch(value)
    if match is None:
        if "${" in value:
            # A silent literal here ships a wrong value into every step env
            # with no error anywhere (estate rule: never a silent wrong
            # answer) — say what the rule is instead.
            from cmru.cli_support import write_config_diagnostic

            write_config_diagnostic(
                f"{where}.{key}: contains ${{...}} but is not a "
                "whole-value ${NAME} / ${NAME:-default} reference — left "
                "LITERAL. Whole-value references only.",
                level="WARN",
            )
        return value
    name, default = match.group(1), match.group(2)
    actual = os.environ.get(name)
    if actual is not None:
        return actual
    if default is not None:
        return default
    _error(
        f"{where}.{key}: ${{{name}}} is not set in the environment and the "
        'reference has no :-default. Set it, export it before invoking cmru, '
        f"or write ${{{name}:-<default>}} to declare one."
    )


_RESERVED_CREDENTIAL_ENV = frozenset({
    "GITHUB_PUSH_PAT", "GITHUB_TOKEN", "CMRU_GIT_AUTH_TOKEN",
})
_RESERVED_CMRU_INTERNAL_ENV = frozenset({
    "CMRU_INTERNAL_RELEASE_PREFLIGHT_FD",
    "CMRU_RELEASE_PREFLIGHT_SNAPSHOT",
    # The release launcher binds its installed controller to the child before
    # any project gate can run; project config may not forge that identity.
    "CMRU_RELEASE_CONTROLLER_VERSION",
    "CMRU_RELEASE_CONTROLLER_WHEEL_SHA256",
    "CMRU_RELEASE_CONTROLLER_FILES_SHA256",
    "CMRU_RELEASE_GATE_COMMIT",
    "CMRU_RELEASE_GATE_VERSION",
    # Exact tagged candidate identity injected only into release artifact and
    # publisher steps; project env must not be able to shadow the source CMRU
    # already gated and tagged.
    "CMRU_RELEASE_COMMIT",
    "CMRU_RELEASE_TAG",
    # Where a publisher reads the curated notes for the version it releases
    # (KI-75); a project cannot redirect its own release notes.
    "CMRU_RELEASE_NOTES_SOURCE",
    # Rigor record step (C-1): cmru-owned inputs of `release.record_step` and the
    # validated outputs handed to the push step; a project cannot forge them.
    "CMRU_RECORD_OUT",
    "CMRU_BUILD_INVENTORY",
    "CMRU_GATE_EVIDENCE_DIR",
    "CMRU_RECORD_JSON",
    "CMRU_RECORD_BODY",
    # The operator's recorded `--skip-gates` reason, published in the release
    # body; a project cannot forge or suppress it.
    "CMRU_RELEASE_GATES_SKIPPED",
})
#: The whole ``CMRU_INTERNAL_`` namespace is cmru's own launch/log state
#: (``CMRU_INTERNAL_BIN``, ``..._RUN_LOG``, ...): a project ``[env]`` may declare none of it.
_RESERVED_CMRU_INTERNAL_PREFIX = "CMRU_INTERNAL_"


def is_reserved_internal_env(name: str) -> bool:
    return name in _RESERVED_CMRU_INTERNAL_ENV or name.startswith(_RESERVED_CMRU_INTERNAL_PREFIX)


def _scalar_env(
    raw: object, where: str, *, reject_credentials: bool,
) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        _error(f"{where} must be a table")
    result: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not key or not isinstance(value, (str, int, float, bool)):
            _error(f"{where} must contain string keys and scalar values")
        if reject_credentials and key in _RESERVED_CREDENTIAL_ENV:
            _error(
                f"{where}.{key} is reserved for resolved publisher credentials; "
                "supply tokens through GITHUB_PUSH_PAT/GITHUB_TOKEN in the invoking "
                "environment or the ignored cmru.secret.toml file"
            )
        if reject_credentials and is_reserved_internal_env(key):
            _error(
                f"{where}.{key} is reserved for CMRU-managed protected context and "
                "cannot be declared in project or orchestration configuration"
            )
        result[key] = _expand_env_reference(str(value), where, key)
    return result


def _github(raw: object) -> Optional[GitHubS2Config]:
    """Parse ``[github]``; ``None`` when the table is absent (optional, E2′)."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        _error("[github] must be a table")
    _reject_unknown(raw, {"owner", "repo", "owner_type", "token_source"}, "github")
    owner = _require(raw, "owner", "github")
    repo = _require(raw, "repo", "github")
    owner_type = _require(raw, "owner_type", "github")
    if not isinstance(owner, str) or not owner.strip() or not isinstance(repo, str) or not repo.strip():
        _error("github.owner and github.repo must be non-empty strings")
    if owner_type not in {"user", "org"}:
        _error("github.owner_type must be 'user' or 'org'")
    token_source = raw.get("token_source")
    if token_source not in TOKEN_SOURCES:
        shown = "missing" if token_source is None else f"{token_source!r}"
        _error(
            f"github.token_source is {shown}: it is mandatory and must be exactly "
            "'gh' (the token comes from `gh auth token --hostname github.com`) or "
            "'cmru' (the token comes from GITHUB_PUSH_PAT/GITHUB_TOKEN or cmru.secret.toml). "
            "Set it in the [github] table of cmru.orchestration.toml (or cmru.toml), "
            'for example token_source = "gh"'
        )
    return GitHubS2Config(
        owner=owner.strip(), repo=repo.strip(), owner_type=owner_type, token=None,
        token_source=token_source,
    )


#: The closed vocabulary of ``[github] token_source`` (KI-94).
TOKEN_SOURCES = ("gh", "cmru")
GH_LOGIN_HINT = "run `gh auth login`"
#: delete:packages is needed by `cmru cleanup` (GHCR package-version deletion).
GH_PACKAGES_HINT = "gh auth refresh -h github.com -s read:packages,write:packages,delete:packages"

_GH_TOKEN_CACHE: list[str] = []
_GH_TOKEN_FAILURE: list[tuple[int, str]] = []


def reset_gh_token_cache() -> None:
    """Forget the cached ``gh`` result (tests; a new login in a long process)."""
    _GH_TOKEN_CACHE.clear()
    _GH_TOKEN_FAILURE.clear()


def gh_token_cached() -> str:
    """One ``gh auth token`` lookup per process, made only where a credential is used.

    A FAILED lookup is cached too (its diagnostic is replayed each time), so
    best-effort callers do not rerun ``gh`` (up to 15 s) for every step/project.
    """
    import contextlib
    import io

    if _GH_TOKEN_CACHE:
        return _GH_TOKEN_CACHE[0]
    if _GH_TOKEN_FAILURE:
        code, text = _GH_TOKEN_FAILURE[0]
        sys.stderr.write(text)
        raise SystemExit(code)
    captured = io.StringIO()
    try:
        with contextlib.redirect_stderr(captured):
            token = _gh_token()
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else exit_codes.CONFIG_ERROR
        _GH_TOKEN_FAILURE.append((code, captured.getvalue()))
        sys.stderr.write(captured.getvalue())
        raise
    _GH_TOKEN_CACHE.append(token)
    return token


def _gh_token() -> str:
    """Return the logged-in ``gh`` user's token (``token_source = "gh"``).

    ``gh`` runs with a minimal environment so an ambient GH_TOKEN/GITHUB_TOKEN
    cannot silently stand in for the login the operator declared.  The token is
    read from stdout only and is never logged, echoed or placed in an error.
    """
    env = {
        key: os.environ[key]
        for key in (
            "PATH", "HOME", "XDG_CONFIG_HOME", "GH_CONFIG_DIR", "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS", "LANG", "LC_ALL",
        )
        if os.environ.get(key)
    }
    command = ["gh", "auth", "token", "--hostname", "github.com"]
    try:
        completed = subprocess.run(
            command, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=15, check=False,
        )
    except FileNotFoundError:
        _error(
            "github.token_source = 'gh' but the `gh` CLI is not installed or not on PATH; "
            "install it, or set token_source = 'cmru' and supply a PAT"
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _error(f"github.token_source = 'gh': `gh auth token` could not run ({type(exc).__name__}); {GH_LOGIN_HINT}")
    token = (completed.stdout or "").strip()
    if completed.returncode != 0 or not token:
        _error(
            "github.token_source = 'gh' but `gh auth token --hostname github.com` "
            f"returned {'no token' if completed.returncode == 0 else f'exit {completed.returncode}'}; "
            f"{GH_LOGIN_HINT} (for GHCR also run `{GH_PACKAGES_HINT}`)"
        )
    return token


def _environment_token() -> str:
    """Return a deliberate invocation-scoped credential, if one was supplied."""
    for env_name in ("GITHUB_PUSH_PAT", "GITHUB_TOKEN"):
        value = (os.getenv(env_name) or "").strip()
        if value:
            return value
    return ""


def _secret_token(raw: object, where: str) -> str:
    if not isinstance(raw, dict):
        _error(f"{where} must be a table")
    if "token_source" in raw:
        _error(
            f"{where}.token_source does not belong in the secret file: set "
            "token_source = 'gh' or 'cmru' in the [github] table of cmru.orchestration.toml "
            "(or cmru.toml); the secret file carries only [github] token"
        )
    _reject_unknown(raw, {"token"}, where)
    token =_require(raw, "token", where)
    if not isinstance(token, str) or not token.strip():
        _error(f"{where}.token must be a non-empty string")
    return token.strip()


def _read_secret_document(secret_path: Path) -> dict:
    """Read one strict secret overlay, returning an empty mapping when absent."""
    if not secret_path.exists():
        return {}
    if not secret_path.is_file():
        _error(f"{secret_path}: expected a regular file")
    try:
        with secret_path.open("rb") as handle:
            raw = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        _error(f"{secret_path}: invalid TOML ({exc})")
    if not isinstance(raw, dict):
        _error(f"{secret_path}: TOML document must be a table")
    _reject_unknown(raw, {"github", "schema_version"}, str(secret_path))
    if "schema_version" in raw and (
        type(raw["schema_version"]) is not int or raw["schema_version"] != 1
    ):
        _error(f"{secret_path}: schema_version must be integer 1")
    if "github" not in raw:
        _error(f"{secret_path}: expected [github]")
    _secret_token(raw["github"], f"{secret_path}: github")
    return raw


def _deep_merge(base: Mapping[str, object], overlay: Mapping[str, object]) -> dict:
    """Merge nested secret tables, with the nearer project document winning."""
    merged = dict(base)
    for key, value in overlay.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(existing, value)
        else:
            merged[key] = value
    return merged


def _resolved_secret_token(raw: Mapping[str, object], where: str) -> str:
    if not raw:
        return ""
    return _secret_token(raw.get("github"), f"{where}: github")


def _load_repository_secrets(
    config_root: Path, project_configs: Mapping[str, Path], *, secret_file: Path | None = None,
    token_source: str = "cmru",
) -> tuple[str, Mapping[str, str]]:
    """Deep-merge root secrets with an optional project-local override.

    The root ``cmru.secret.toml`` owns repository credentials.  A project may carry
    a same-shaped ``<project>/cmru.secret.toml`` which overlays that root document
    only for operations on that project.  Thus a copied project remains portable,
    while an estate still has one obvious default credential source.
    """
    try:
        handoff = credential_handoff.child_handoff()
    except RuntimeError as exc:
        _error(str(exc))
    if handoff is not None:
        # A release-transaction child never reads a credential file: its parent
        # resolved the credential on the host and handed it over a private pipe.
        if handoff.nested:
            root_token = _environment_token()
            return root_token, {name: root_token for name in project_configs}
        return handoff.root, {
            name: handoff.projects.get(name, handoff.root) for name in project_configs
        }
    if token_source == "gh":
        # KI-94: the declared source is authoritative. No secret file is read
        # (so none is needed in a worktree) and GITHUB_PUSH_PAT/GITHUB_TOKEN do
        # not shadow the login.  The token then flows through the same
        # reserved-credential handling as any resolved PAT.
        # Lazy: the lookup happens when a credential is first read (L5: short
        # timeout, one cached call per process), not at config load.
        lazy = LazyGhToken()
        return lazy, {name: lazy for name in project_configs}
    config_root = config_root.resolve()
    root_secret_path = (
        secret_file.expanduser().resolve()
        if secret_file is not None
        else config_root / "cmru.secret.toml"
    )
    if secret_file is not None and not root_secret_path.is_file():
        _error(f"{root_secret_path}: explicitly selected secret file is missing or not a regular file")
    root_raw = _read_secret_document(root_secret_path)
    root_token = _resolved_secret_token(root_raw, str(root_secret_path))

    environment_token = _environment_token()
    if environment_token:
        return environment_token, {
            name: environment_token for name in project_configs
        }

    project_tokens: dict[str, str] = {}
    for project_name, project_config in project_configs.items():
        project_root = project_config.parent.resolve()
        overlay_raw = {} if project_root == config_root else _read_secret_document(
            project_root / "cmru.secret.toml"
        )
        merged = _deep_merge(root_raw, overlay_raw)
        project_tokens[project_name] = _resolved_secret_token(
            merged, str(project_root / "cmru.secret.toml"),
        )
    return root_token, project_tokens


def _targets(raw: object) -> Optional[TargetsConfig]:
    """Parse ``[targets]``; ``None`` when the table is absent (optional, E2′)."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        _error("[targets] must be a table")
    _reject_unknown(raw, {"host", "registry"}, "targets")
    host = _require(raw, "host", "targets")
    registry = _require(raw, "registry", "targets")
    if not isinstance(host, str) or not host.strip():
        _error("targets.host must be a non-empty string")
    return TargetsConfig(host=host.strip(), registry=_string_list(registry, "targets.registry"))


def _validate_no_progress_timeout(value: object, where: str) -> None:
    """Validate the shared finite-only watchdog value with the public diagnostic."""
    finite = False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            finite = math.isfinite(float(value))
        except OverflowError:
            finite = False
    if not finite or value <= 0:
        _error(
            f"{where} must be a finite number of seconds greater than 0; got {value!r}"
        )


def _validate_runner_steps(raw_steps: object) -> dict[str, dict]:
    """Validate the one runner grammar shared by direct and orchestrated runs."""
    if not isinstance(raw_steps, dict) or not raw_steps:
        _error("[steps] is required and must be a non-empty table")
    known_step_keys = {
        "commands", "bake_set_prefix", "bake_set_vars", "no_cache_env", "clean_dirs",
        "required_env", "login", "env", "env_command", "quiet",
        "no_progress_timeout_seconds", "progress_paths",
    }
    result: dict[str, dict] = {}
    for step_name, step in raw_steps.items():
        where = f"steps.{step_name}"
        if not isinstance(step_name, str) or not step_name or not isinstance(step, dict):
            _error("[steps.<name>] entries must be non-empty named tables")
        _reject_unknown(step, known_step_keys, where)
        if "no_progress_timeout_seconds" in step:
            _validate_no_progress_timeout(
                step["no_progress_timeout_seconds"],
                f"{where}.no_progress_timeout_seconds",
            )
        if "progress_paths" in step:
            _string_list(step["progress_paths"], f"{where}.progress_paths")
        commands = step.get("commands")
        if not isinstance(commands, list) or not commands:
            _error(f"{where}.commands must be a non-empty list")
        for index, command in enumerate(commands):
            command_where = f"{where}.commands[{index}]"
            if not isinstance(command, dict):
                _error(f"{command_where} must be a table")
            _reject_unknown(command, {"label", "argv", "cwd"}, command_where)
            label = _require(command, "label", command_where)
            cwd = _require(command, "cwd", command_where)
            if not isinstance(label, str) or not label.strip() or not isinstance(cwd, str) or not cwd.strip():
                _error(f"{command_where}.label and .cwd must be non-empty strings")
            _string_list(_require(command, "argv", command_where), f"{command_where}.argv")
        for key in ("bake_set_vars", "clean_dirs", "required_env", "env_command"):
            if key in step:
                _string_list(step[key], f"{where}.{key}")
        for key in ("bake_set_prefix", "no_cache_env"):
            if key in step and (not isinstance(step[key], str) or not step[key].strip()):
                _error(f"{where}.{key} must be a non-empty string")
        if not isinstance(step.get("quiet"), bool):
            _error(f"{where}.quiet must be explicitly true or false")
        _scalar_env(step.get("env", {}), f"{where}.env", reject_credentials=True)
        login = step.get("login")
        if login is not None:
            if not isinstance(login, dict):
                _error(f"{where}.login must be a table")
            _reject_unknown(login, {"registry", "username_env", "token_env", "required"}, f"{where}.login")
            for key in ("registry", "username_env", "token_env"):
                value = _require(login, key, f"{where}.login")
                if not isinstance(value, str) or not value.strip():
                    _error(f"{where}.login.{key} must be a non-empty string")
            if not isinstance(login.get("required"), bool):
                _error(f"{where}.login.required must be true or false")
        result[step_name] = step
    return result


def _parse_project_document(
    config_path: Path, *, require_repository_facts: bool = True,
) -> tuple[ProjectS2Config, Optional[GitHubS2Config], Optional[TargetsConfig]]:
    raw = _read_toml(config_path, PROJECT_CONFIG_FILENAME)
    _reject_unknown(
        raw,
        {
            "schema_version", "github", "targets", "env", "build_metadata", "project",
            "runtime", "runner", "steps", "project_metadata", "versions",
        },
        PROJECT_CONFIG_FILENAME,
    )
    if raw.get("schema_version") != 1:
        _error(f"{PROJECT_CONFIG_FILENAME}.schema_version must be exactly 1")
    runtime_raw = raw.get("runtime")
    if not isinstance(runtime_raw, dict):
        _error("[runtime] is required; declare kind = 'none' or 'ciu'")
    _reject_unknown(runtime_raw, {"kind"}, "runtime")
    runtime_kind = _require(runtime_raw, "kind", "runtime")
    if not isinstance(runtime_kind, str) or runtime_kind not in {"none", "ciu"}:
        _error("runtime.kind must be one of: none, ciu")
    if require_repository_facts:
        github = _github(raw.get("github"))
        targets = _targets(raw.get("targets"))
    else:
        if "github" in raw or "targets" in raw:
            _error(
                f"{config_path}: [github] and [targets] are central orchestration facts; "
                "remove the project-local duplicate"
            )
        github = None
        targets = None
    env = _scalar_env(raw.get("env", {}), "env", reject_credentials=True)
    metadata = _scalar_env(
        raw.get("build_metadata", {}), "build_metadata", reject_credentials=False,
    )
    runner = raw.get("runner", {})
    if not isinstance(runner, dict):
        _error("[runner] must be a table")
    _reject_unknown(runner, {"no_progress_timeout_seconds"}, "runner")
    if "no_progress_timeout_seconds" in runner:
        _validate_no_progress_timeout(
            runner["no_progress_timeout_seconds"],
            "runner.no_progress_timeout_seconds",
        )
    versions = _parse_versions(
        raw.get("versions"), f"{PROJECT_CONFIG_FILENAME} [versions]",
        allow_partial=not require_repository_facts,
    )
    if set(metadata) - {"date_env", "date_format"}:
        _error("build_metadata only permits date_env and date_format")
    if "project_metadata" in raw and not isinstance(raw["project_metadata"], dict):
        _error("[project_metadata] must be a table")
    project_raw = raw.get("project")
    if not isinstance(project_raw, dict):
        _error("[project] is required")
    _reject_unknown(
        project_raw,
        {"id", "description", "template_revision", "prefix", "artifacts", "scm_dist", "version",
         "release", "installer", "variants", "tool_dependencies", "vendored",
         "wheel_pyprojects", "auto_install", "remote_rollout"},
        "project",
    )
    name = _require(project_raw, "id", "project")
    description = _require(project_raw, "description", "project")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        _error("project.id must be a lowercase project identifier")
    if name == "all":
        _error("project.id='all' is reserved for estate-wide selection")
    if not isinstance(description, str) or not description.strip():
        _error("project.description must be a non-empty string")

    prefix = _require(project_raw, "prefix", "project")
    if not isinstance(prefix, str) or not prefix.strip():
        _error("project.prefix must be a non-empty string")
    artifacts = _parse_artifacts(name, project_raw)
    auto_install = _parse_rollout_destinations(name, project_raw, "auto_install", artifacts)
    remote_rollout = _parse_rollout_destinations(name, project_raw, "remote_rollout", artifacts)
    template_revision = project_raw.get("template_revision")
    if template_revision is not None and (
        not isinstance(template_revision, int) or template_revision < 1
    ):
        _error("project.template_revision must be a positive integer")
    scm_dist = project_raw.get("scm_dist")
    if scm_dist is not None and (not isinstance(scm_dist, str) or not scm_dist.strip()):
        _error("project.scm_dist must be a non-empty string when present")
    version_raw = _require_table(project_raw, "version", "project")
    version = _parse_version(version_raw, name)

    release = project_raw.get("release")
    if not isinstance(release, dict):
        _error("project.release is required and must be a table")
    _reject_unknown(
        release, {
            "git_tag", "build_step", "commit_generated", "changelog", "artifact_dirs",
            "evidence_paths", "record_step",
        },
        "project.release",
    )
    if not isinstance(release.get("git_tag"), bool):
        _error("project.release.git_tag is required and must be true or false")
    build_step = release.get("build_step")
    if not isinstance(build_step, str) or not build_step.strip():
        _error("project.release.build_step is required and must name one declared step")
    if "commit_generated" in release:
        _string_list(release["commit_generated"], "project.release.commit_generated")
    artifact_dirs = _string_list(release.get("artifact_dirs", []), "project.release.artifact_dirs")
    for artifact_dir in artifact_dirs:
        candidate = Path(artifact_dir)
        if candidate.is_absolute() or ".." in candidate.parts or candidate.name in ("", "."):
            _error("project.release.artifact_dirs must contain project-relative directories")
    evidence_paths = _project_relative_paths(
        release.get("evidence_paths", []),
        "project.release.evidence_paths",
        config_path.parent.resolve(),
    )
    changelog: Optional[str] = "CHANGES.md"
    if "changelog" in release:
        value = release["changelog"]
        if value is False:
            changelog = None
        elif not isinstance(value, str) or not value.strip():
            _error("project.release.changelog must be a non-empty string or false")
        else:
            candidate = Path(value)
            if candidate.is_absolute() or ".." in candidate.parts or candidate.name in ("", "."):
                _error("project.release.changelog must be project-relative")
            changelog = value.strip()

    installer: Optional[InstallerConfig] = None
    if "installer" in project_raw:
        installer = _parse_installer(name, project_raw["installer"])
    variants = _parse_variants(name, project_raw)
    tool_dependencies = _parse_tool_dependencies(name, project_raw)
    vendored = _parse_vendored(name, project_raw)
    wheel_pyprojects = _parse_wheel_pyprojects(name, project_raw)
    steps = _validate_runner_steps(raw.get("steps"))
    required_steps = {"run-tests", "push"}
    missing_steps = sorted(required_steps - set(steps))
    if missing_steps:
        _error(
            "[steps] must explicitly declare every release phase: "
            f"missing {', '.join(missing_steps)}"
        )
    if build_step not in steps:
        _error(f"project.release.build_step={build_step!r} is not declared in [steps]")
    if build_step == "push":
        # KI-56: the release tag is rolled back when the build phase fails; that
        # rollback is only safe because the build phase publishes nothing. The
        # `push` step is the publishing phase, so it must never double as the build.
        _error(
            "project.release.build_step='push' is refused: the push step publishes, and the "
            "release tag rollback after a failed build phase is only safe when the build "
            "phase has published nothing. Declare a separate non-publishing build step."
        )
    record_step = _parse_record_step(release, steps, build_step)
    return (
        ProjectS2Config(
            name=name,
            template_revision=template_revision,
            prefix=prefix.strip(),
            artifacts=artifacts,
            scm_dist=scm_dist.strip() if isinstance(scm_dist, str) else None,
            version=version,
            installer=installer,
            steps=steps,
            changelog=changelog,
            variants=variants,
            tool_dependencies=tool_dependencies,
            vendored=vendored,
            wheel_pyprojects=wheel_pyprojects,
            description=description.strip(),
            project_root=config_path.parent.resolve(),
            env=env,
            build_metadata=metadata,
            artifact_dirs=artifact_dirs,
            evidence_paths=evidence_paths,
            build_step=build_step,
            record_step=record_step,
            runtime_kind=runtime_kind,
            versions=versions,
            auto_install=auto_install,
            remote_rollout=remote_rollout,
        ),
        github,
        targets,
    )


def _parse_cleanup(raw: object) -> CleanupS2Config:
    if not isinstance(raw, dict):
        _error(f"[cleanup] is required in {ORCHESTRATION_CONFIG_FILENAME}")
    _reject_unknown(raw, {"max_age_days", "release_tag_prefixes", "keep_release_tags", "ghcr_packages", "ghcr_delete_packages"}, "cleanup")
    if "max_age_days" in raw and (not isinstance(raw["max_age_days"], int) or raw["max_age_days"] <= 0):
        _error("cleanup.max_age_days must be a positive integer")
    required = ("release_tag_prefixes", "keep_release_tags", "ghcr_packages", "ghcr_delete_packages")
    for key in required:
        _string_list(_require(raw, key, "cleanup"), f"cleanup.{key}")
    return CleanupS2Config(
        max_age_days=raw.get("max_age_days"),
        release_tag_prefixes=list(raw["release_tag_prefixes"]),
        keep_release_tags=list(raw["keep_release_tags"]),
        ghcr_packages=list(raw["ghcr_packages"]),
        ghcr_delete_packages=list(raw["ghcr_delete_packages"]),
    )


def _load_project_config(config_path: Path, *, secret_file: Path | None = None) -> ForgeConfig:
    project, github, targets = _parse_project_document(config_path)
    project_tokens: Mapping[str, str] = {}
    if github is None or targets is None:
        # E2′: a resolve-only project document declares neither [github] nor
        # [targets]. One without the other is a partial declaration, not a
        # resolve-only config: refuse it rather than guess which was meant.
        if (github is None) != (targets is None):
            missing = "[github]" if github is None else "[targets]"
            _error(
                f"{config_path}: {missing} is missing; declare both [github] and "
                "[targets], or neither for a resolve-only config"
            )
    else:
        root_token, project_tokens = _load_repository_secrets(
            config_path.parent, {project.name: config_path}, secret_file=secret_file,
            token_source=github.token_source,
        )
        github = GitHubS2Config(
            owner=github.owner, repo=github.repo, owner_type=github.owner_type,
            token=root_token or None, token_source=github.token_source,
        )
    orchestration = OrchestrationConfig(
        project_order=[project.name],
        default_steps=["run-tests", "build", "push"], execution_mode="project-first",
        project_configs={project.name: config_path}, dependencies={project.name: []},
    )
    return ForgeConfig(
        github=github, targets=targets, orchestration=orchestration, cleanup=None,
        projects={project.name: project}, repo_root=config_path.parent.resolve(), env=project.env,
        project_tokens=project_tokens,
    )


def _load_orchestration_config(
    config_path: Path, *, secret_file: Path | None = None,
) -> ForgeConfig:
    raw = _read_toml(config_path, ORCHESTRATION_CONFIG_FILENAME)
    _reject_unknown(
        raw, {"schema_version", "github", "targets", "orchestration", "cleanup", "versions"},
        ORCHESTRATION_CONFIG_FILENAME,
    )
    if raw.get("schema_version") != 1:
        _error(f"{ORCHESTRATION_CONFIG_FILENAME}.schema_version must be exactly 1")
    github = _github(raw.get("github"))
    targets = _targets(raw.get("targets"))
    if (github is None) != (targets is None):
        missing = "[github]" if github is None else "[targets]"
        _error(
            f"{ORCHESTRATION_CONFIG_FILENAME}: {missing} is missing; declare both "
            "[github] and [targets], or neither for a resolve-only root"
        )
    # E2′: [cleanup] is estate release policy, checked where it always was
    # (the end of the loader) so other orchestrator errors keep their order.
    versions = _parse_versions(
        raw.get("versions"), f"{ORCHESTRATION_CONFIG_FILENAME} [versions]",
    )
    discovery = versions.get("discovery", {})
    project_discovery_keys = {"pypi_extras", "requirements_files"} & set(discovery)
    if project_discovery_keys:
        _error(
            f"{ORCHESTRATION_CONFIG_FILENAME} [versions.discovery] may set scope only; "
            "pypi_extras and requirements_files belong in each project's cmru.toml"
        )
    orch_raw = raw.get("orchestration")
    if not isinstance(orch_raw, dict):
        _error("[orchestration] is required")
    _reject_unknown(
        orch_raw,
        {"project_order", "default_projects", "default_steps", "execution_mode", "defaults", "project"},
        "orchestration",
    )
    for key in ("project_order", "default_steps"):
        _string_list(_require(orch_raw, key, "orchestration"), f"orchestration.{key}")
    if "default_projects" in orch_raw and str(config_path) not in _DEFAULT_PROJECTS_WARNED:
        # CLI-04: the key was required and validated but never read (an omitted
        # target selects the current project, or every orchestrated project at
        # the estate root). Accept it for one release, warn once per config
        # path (a run loads the config more than once), ignore.
        import sys

        _DEFAULT_PROJECTS_WARNED.add(str(config_path))
        print(
            "[WARN] orchestration.default_projects is ignored and will be removed; "
            "an omitted target selects the current project or every orchestrated "
            "project at the estate root",
            file=sys.stderr,
        )
    execution_mode = _require(orch_raw, "execution_mode", "orchestration")
    if execution_mode not in {"project-first", "step-first"}:
        _error("orchestration.execution_mode must be 'project-first' or 'step-first'")
    entries = orch_raw.get("project")
    if not isinstance(entries, dict) or not entries:
        _error("[orchestration.project.<id>] entries are required")
    docs: dict[str, ProjectS2Config] = {}
    paths: dict[str, Path] = {}
    dependencies: dict[str, List[str]] = {}
    defaults_raw = orch_raw.get("defaults", {})
    if not isinstance(defaults_raw, dict):
        _error("orchestration.defaults must be a table")
    _reject_unknown(defaults_raw, {"env"}, "orchestration.defaults")
    shared_env = _scalar_env(
        defaults_raw.get("env"), "orchestration.defaults.env", reject_credentials=True,
    )
    for project_id, entry in entries.items():
        where = f"orchestration.project.{project_id}"
        if project_id == "all":
            _error("orchestration.project.all is reserved for estate-wide selection")
        if not isinstance(entry, dict):
            _error(f"[{where}] must be a table")
        _reject_unknown(entry, {"config", "depends_on"}, where)
        config_value = _require(entry, "config", where)
        if not isinstance(config_value, str) or not config_value.strip():
            _error(f"{where}.config must be a non-empty project-relative path")
        config_rel = Path(config_value)
        if config_rel.is_absolute() or ".." in config_rel.parts or config_rel.name != PROJECT_CONFIG_FILENAME:
            _error(
                f"{where}.config must be a project-relative path ending in "
                f"{PROJECT_CONFIG_FILENAME}"
            )
        dependencies[project_id] = _string_list(entry.get("depends_on", []), f"{where}.depends_on")
        project_path = (config_path.parent / config_rel).resolve()
        project, _project_github, _project_targets = _parse_project_document(
            project_path, require_repository_facts=False,
        )
        if project.name != project_id:
            _error(f"{where}.config declares project.id={project.name!r}, expected {project_id!r}")
        # Project version tables may be partial overlays. Validate the effective
        # target shape now, while preserving the ownership boundary used by the
        # resolver: root targets keep root policy/state; project-declared targets
        # use this project's policy and state.
        try:
            parse_versions_section(
                deep_merge_versions(versions, dict(project.versions)),
                f"{project_path}: effective [versions]",
            )
        except ValueError as exc:
            _error(str(exc))
        try:
            project_path.parent.relative_to(config_path.parent.resolve())
        except ValueError:
            _error(f"{where}.config resolves outside the orchestration root")
        docs[project_id] = project
        paths[project_id] = project_path
    # This is an explicit estate policy, not a consumer-side fallback: project
    # values deliberately override a key only when the project owns a distinct
    # fact, and every runner receives the resolved effective environment.
    # A project loaded by itself remains portable, so it must still declare
    # every input it needs outside this estate policy.
    docs = {
        name: replace(project, env={**shared_env, **project.env})
        for name, project in docs.items()
    }
    known = set(docs)
    root_token, project_tokens = None, {}
    if github is not None:
        root_token, project_tokens = _load_repository_secrets(
            config_path.parent, paths, secret_file=secret_file,
            token_source=github.token_source,
        )
    unknown =sorted(set(orch_raw["project_order"]) - known)
    if unknown:
        _error(f"orchestration.project_order names unknown project(s): {unknown}")
    for project_id, deps in dependencies.items():
        unknown = sorted(set(deps) - known)
        if unknown:
            _error(f"orchestration.project.{project_id}.depends_on names unknown project(s): {unknown}")
        if project_id in deps:
            _error(f"orchestration.project.{project_id}.depends_on must not include itself")
    positions = {project_id: index for index, project_id in enumerate(orch_raw["project_order"])}
    if len(positions) != len(orch_raw["project_order"]):
        _error("orchestration.project_order must not contain duplicate projects")
    for project_id, deps in dependencies.items():
        if project_id not in positions:
            _error(f"orchestration.project_order must include declared project {project_id!r}")
        for dependency in deps:
            if dependency not in positions:
                _error(
                    f"orchestration.project_order must include dependency {dependency!r} "
                    f"of {project_id!r}"
                )
            # Self edges were refused above; the unique project_order positions
            # make equality impossible here for distinct project IDs.
            if positions[dependency] > positions[project_id]:
                _error(
                    f"orchestration.project.{project_id}.depends_on requires {dependency!r} "
                    "to appear earlier in orchestration.project_order"
                )
    if github is not None:
        github = GitHubS2Config(
            owner=github.owner, repo=github.repo, owner_type=github.owner_type,
            token=root_token or None, token_source=github.token_source,
        )
    if github is None and raw.get("cleanup") is None:
        # E2′: a resolve-only root (no [github]/[targets]) may omit [cleanup].
        cleanup = None
    else:
        cleanup = _parse_cleanup(raw.get("cleanup"))
    return ForgeConfig(
        github=github, targets=targets,
        orchestration=OrchestrationConfig(
            project_order=list(orch_raw["project_order"]),
            default_steps=list(orch_raw["default_steps"]), execution_mode=str(execution_mode),
            project_configs=paths, dependencies=dependencies,
        ),
        cleanup=cleanup, projects=docs,
        repo_root=config_path.parent.resolve(), env=shared_env,
        project_tokens=project_tokens, versions=versions,
    )


def load_forge_config(
    config_path: Path, *, require_orchestration: bool = False,
    secret_file: Path | None = None,
) -> ForgeConfig:
    """Load exactly one of the two strict CMRU config documents."""
    config_path = config_path.expanduser().resolve()
    if config_path.name == PROJECT_CONFIG_FILENAME:
        config = _load_project_config(config_path, secret_file=secret_file)
    elif config_path.name == ORCHESTRATION_CONFIG_FILENAME:
        config = _load_orchestration_config(config_path, secret_file=secret_file)
    else:
        _error("CMRU configuration must be named " + " or ".join(sorted(CONFIG_FILENAMES)))
    if require_orchestration and config_path.name != ORCHESTRATION_CONFIG_FILENAME:
        _error(f"this estate-level verb requires {ORCHESTRATION_CONFIG_FILENAME}")
    return config


def effective_versions_for_project(forge: ForgeConfig, project_name: str) -> dict:
    """Return root defaults plus the selected project's version declarations.

    The caller still resolves shared root targets separately under the root
    age window. A project overlay can change only its own target resolutions.
    """
    project = forge.projects.get(project_name)
    if project is None:
        _error(f"unknown project {project_name!r} in effective version selection")
    try:
        return parse_versions_section(
            deep_merge_versions(dict(forge.versions), dict(project.versions)),
            f"effective [versions] for project {project_name}",
        )
    except ValueError as exc:
        _error(str(exc))


def _ancestors(path: Path) -> list[Path]:
    current = path.resolve()
    return [current, *current.parents]


def _contains(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _nearest_file(cwd: Path, filename: str) -> Optional[Path]:
    for directory in _ancestors(cwd):
        candidate = directory / filename
        if candidate.exists():
            if not candidate.is_file():
                _error(f"{candidate}: expected a regular file")
            return candidate
    return None


def _project_for_directory(forge: ForgeConfig, cwd: Path) -> Optional[str]:
    """Return the deepest registered project containing *cwd*."""
    if forge.orchestration is None:
        return None
    matches = [
        (name, path.parent.resolve())
        for name, path in forge.orchestration.project_configs.items()
        if _contains(path.parent, cwd)
    ]
    if not matches:
        return None
    return max(matches, key=lambda item: len(item[1].parts))[0]


def _refuse_unregistered_project(forge: ForgeConfig, cwd: Path) -> None:
    """Refuse a local project contract hidden by a central registry."""
    if forge.orchestration is None:
        return
    root = forge.repo_root
    registered = {
        path.resolve()
        for path in forge.orchestration.project_configs.values()
    }
    for directory in _ancestors(cwd):
        candidate = directory / PROJECT_CONFIG_FILENAME
        if not _contains(root, candidate):
            continue
        if candidate.exists() and candidate.resolve() not in registered:
            _error(
                f"{candidate}: project config is not registered by the nearest "
                f"{ORCHESTRATION_CONFIG_FILENAME} at {root / ORCHESTRATION_CONFIG_FILENAME}"
            )
        if directory == root:
            break


def resolve_invocation_context(
    config_path: Optional[Path] = None, *, cwd: Optional[Path] = None,
) -> InvocationContext:
    """Find the nearest CMRU root and resolve the implicit project scope.

    Discovery deliberately follows filesystem ancestors to ``/``. Git is a
    project fact, not a boundary for a user-owned CMRU root serving multiple
    repositories.
    """
    current = (cwd or Path.cwd()).resolve()
    explicit = config_path is not None
    if config_path is not None:
        selected_reference = config_path.expanduser()
        if not selected_reference.is_absolute():
            selected_reference = Path.cwd() / selected_reference
        selected = selected_reference.resolve()
    else:
        selected_reference = _nearest_file(current, ORCHESTRATION_CONFIG_FILENAME)
        if selected_reference is None:
            selected_reference = _nearest_file(current, PROJECT_CONFIG_FILENAME)
        if selected_reference is None:
            selected_reference = current / PROJECT_CONFIG_FILENAME
        selected = selected_reference.resolve()
    if selected.name == ORCHESTRATION_CONFIG_FILENAME:
        forge = load_forge_config(selected)
        _refuse_unregistered_project(forge, current)
        project_name = _project_for_directory(forge, current)
        git_scope = (
            _git_scope(forge.orchestration.project_configs[project_name].parent)
            if project_name and forge.orchestration is not None else {}
        )
        return InvocationContext(
            config_path=selected,
            config_reference_path=selected_reference,
            config_kind="orchestration",
            cmru_root=selected.parent.resolve(),
            project_name=project_name,
            scope="project" if project_name else "estate",
            **git_scope,
        )
    if selected.name == PROJECT_CONFIG_FILENAME:
        forge = load_forge_config(selected)
        project_name = next(iter(forge.projects))
        if not explicit and not _contains(selected.parent, current):
            _error(f"{selected}: current directory is outside the selected project root")
        git_scope = _git_scope(selected.parent)
        return InvocationContext(
            config_path=selected,
            config_reference_path=selected_reference,
            config_kind="project",
            cmru_root=selected.parent.resolve(),
            project_name=project_name,
            scope="project",
            **git_scope,
        )
    _error(
        f"CMRU configuration must be named {PROJECT_CONFIG_FILENAME} or "
        f"{ORCHESTRATION_CONFIG_FILENAME}"
    )
    raise AssertionError("unreachable")
