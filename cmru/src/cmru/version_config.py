"""Strict parser helpers for the public ``[versions]`` configuration.

The regular CMRU config loader owns this grammar. Keeping the version policy
schema in a separate module lets the network resolver share the same vocabulary
without making release orchestration depend on registry clients.
"""
from __future__ import annotations

import copy
import re
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Mapping
from urllib.parse import urlsplit

from cmru.version_registry import RegistryError, validate_constraint, version_satisfies


SOURCE_FIELDS = {
    "npm": {"name", "registry", "token_env", "username_env", "password_env"},
    "pypi": {"name", "registry", "token_env", "username_env", "password_env"},
    "go": {"module", "proxy", "token_env", "username_env", "password_env"},
    "oci": {
        "image", "tag", "selection", "digest", "reason", "internal",
        "token_env", "username_env", "password_env",
    },
    # KI-250: a wheel this estate publishes lives on a versioned GitHub Release.
    # `release_tag` and `asset` are `{version}` templates, and the digest is read
    # from the ``.sha256`` sidecar asset published beside the wheel.
    "github-release": {
        "repository", "release_tag", "asset", "internal", "label",
        "token_env", "username_env", "password_env",
    },
}

#: The source kinds that may declare themselves internal (no 14-day minimum age).
_INTERNAL_SOURCE_KINDS = {"oci", "github-release"}

_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_PACKAGE_NAME = re.compile(r"^(?:@[a-z0-9._-]+/)?[a-z0-9][a-z0-9._-]*$", re.IGNORECASE)
_GO_MODULE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._~/-]*$")
_IMAGE = re.compile(r"^[a-z0-9.-]+(?::[0-9]+)?/[a-z0-9._/-]+$", re.IGNORECASE)
_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LABEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_RESOLVED_REGIMES = {"dev-build", "released"}


def _fail(message: str) -> None:
    raise ValueError(message)


def _keys(raw: dict, allowed: set[str], where: str) -> None:
    unknown = sorted(set(raw) - allowed)
    if unknown:
        _fail(f"{where}: unknown keys {unknown}")


def _nonempty(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{where} must be a non-empty string")
    return value.strip()


def _discovery(raw: object, where: str) -> dict:
    if not isinstance(raw, dict):
        _fail(f"{where} must be a table")
    _keys(raw, {"scope", "pypi_extras", "requirements_files"}, where)
    result: dict = {}
    scope = raw.get("scope")
    if scope is not None:
        if not isinstance(scope, str) or scope not in {"shipped", "all"}:
            _fail(f"{where}.scope must be one of: shipped, all")
        result["scope"] = scope
    extras = raw.get("pypi_extras", [])
    if not isinstance(extras, list):
        _fail(f"{where}.pypi_extras must be an array of extra names")
    clean_extras: list[str] = []
    normalized_extras: set[str] = set()
    for index, item in enumerate(extras):
        value = _nonempty(item, f"{where}.pypi_extras[{index}]")
        normalized = re.sub(r"[-_.]+", "-", value).lower()
        if normalized in normalized_extras:
            _fail(f"{where}.pypi_extras contains duplicate normalized name {value!r}")
        normalized_extras.add(normalized)
        clean_extras.append(value)
    if clean_extras:
        result["pypi_extras"] = clean_extras
    if result.get("scope") == "all" and clean_extras:
        _fail(f"{where}.pypi_extras is redundant when scope = 'all'")

    files = raw.get("requirements_files", [])
    if not isinstance(files, list):
        _fail(f"{where}.requirements_files must be an array of project-relative paths")
    clean_files: list[str] = []
    seen_files: set[str] = set()
    for index, item in enumerate(files):
        value = _nonempty(item, f"{where}.requirements_files[{index}]")
        path = PurePosixPath(value)
        if (
            path.is_absolute()
            or not path.parts
            or any(part in {"", ".", ".."} for part in path.parts)
            or path.suffix not in {".in", ".txt"}
        ):
            _fail(
                f"{where}.requirements_files[{index}] must be a project-relative .in or .txt path "
                "without '.' or '..' components"
            )
        normalized = path.as_posix()
        if normalized in seen_files:
            _fail(f"{where}.requirements_files contains duplicate path {normalized!r}")
        seen_files.add(normalized)
        clean_files.append(normalized)
    if clean_files:
        result["requirements_files"] = clean_files
    return result


def _https_url(value: object, where: str) -> str:
    url = _nonempty(value, where)
    try:
        parts = urlsplit(url)
    except ValueError:
        _fail(f"{where} must be a valid HTTPS URL")
    if parts.scheme != "https":
        _fail(f"{where} must be an HTTPS URL")
    if not parts.hostname:
        _fail(f"{where} must include a host")
    if parts.username is not None:
        _fail(f"{where} must be an HTTPS URL without embedded credentials, query, or fragment")
    if "?" in url.split("#", 1)[0]:
        _fail(f"{where} must not contain a query or fragment")
    if "#" in url:
        _fail(f"{where} must not contain a query or fragment")
    if parts.netloc.endswith(":"):
        _fail(f"{where} must contain a valid port")
    try:
        port = parts.port
    except ValueError:
        _fail(f"{where} must contain a valid port")
    if port is not None and not 1 <= port <= 65535:
        _fail(f"{where} must contain a valid port")
    return url.rstrip("/")


def _version_template(value: object, where: str, *, suffix: str | None = None) -> str:
    """A ``{version}`` template naming exactly one file or release tag.

    One placeholder, so the version cannot be half-written into the name; no
    path separators, so a release asset stays an asset; and an optional
    ``suffix`` the rendered name must end with, because this source kind resolves
    a WHEEL and a declared asset naming anything else would record a digest for
    a file the build cannot install.
    """
    template = _nonempty(value, where)
    if template.count("{version}") != 1:
        _fail(f"{where} must contain exactly one {{version}} placeholder")
    placeholders = re.findall(r"\{([^{}]+)\}", template)
    if any(token != "version" for token in placeholders):
        _fail(f"{where} supports only the {{version}} placeholder")
    if "{{" in template or "}}" in template:
        _fail(f"{where} contains malformed placeholders")
    rendered_literal = template.replace("{version}", "0.0.0")
    if (
        any(character.isspace() for character in rendered_literal)
        or "/" in rendered_literal or "\\" in rendered_literal
        or ".." in rendered_literal
    ):
        _fail(f"{where} must be a plain name without whitespace, path separators or '..'")
    if suffix is not None and not rendered_literal.endswith(suffix):
        _fail(f"{where} must name a {suffix} file")
    return template


def _source(raw: object, source_type: str, where: str, *, allow_partial: bool) -> dict:
    if not isinstance(raw, dict):
        _fail(f"{where} must be a table")
    _keys(raw, SOURCE_FIELDS[source_type], where)
    result = copy.deepcopy(raw)
    if source_type in {"npm", "pypi"}:
        for key in ("name", "registry"):
            if key not in raw and allow_partial:
                continue
            value = _nonempty(raw.get(key), f"{where}.{key}")
            if key == "name" and not _PACKAGE_NAME.fullmatch(value):
                _fail(f"{where}.name is not a valid registry package name")
            result[key] = value if key == "name" else _https_url(value, f"{where}.{key}")
    elif source_type == "go":
        for key in ("module", "proxy"):
            if key not in raw and allow_partial:
                continue
            value = _nonempty(raw.get(key), f"{where}.{key}")
            if key == "module" and (not _GO_MODULE.fullmatch(value) or ".." in value.split("/")):
                _fail(f"{where}.module is not a valid Go module path")
            result[key] = value if key == "module" else _https_url(value, f"{where}.{key}")
    elif source_type == "oci":
        selection = raw.get("selection", "semver")
        if not isinstance(selection, str) or selection not in {"semver", "rolling"}:
            _fail(f"{where}.selection must be one of: semver, rolling")
        internal = raw.get("internal", False)
        if not isinstance(internal, bool):
            _fail(f"{where}.internal must be a boolean")
        digest = raw.get("digest", True)
        if not isinstance(digest, bool):
            _fail(f"{where}.digest must be a boolean")
        digest_reason = raw.get("reason")
        if digest is False:
            if not allow_partial:
                if selection != "semver":
                    _fail(f"{where}.digest = false is supported only for semver selection")
                result["reason"] = _nonempty(digest_reason, f"{where}.reason")
            elif digest_reason is not None:
                result["reason"] = _nonempty(digest_reason, f"{where}.reason")
        elif digest_reason is not None and not allow_partial:
            _fail(f"{where}.reason requires digest = false")
        elif digest_reason is not None:
            result["reason"] = _nonempty(digest_reason, f"{where}.reason")
        # Only the OPT-OUT is kept: `digest = true` is the default and must read exactly
        # like an undeclared `.oci` table, so recording a decision nobody made would make
        # two equivalent declarations behave differently.
        if digest is False:
            result["digest"] = False
        image = _nonempty(raw.get("image"), f"{where}.image") if "image" in raw or not allow_partial else None
        if image is not None:
            if not _IMAGE.fullmatch(image) or ".." in image.split("/"):
                _fail(f"{where}.image must be a fully-qualified registry/repository name")
            result["image"] = image
        tag = _nonempty(raw.get("tag"), f"{where}.tag") if "tag" in raw or not allow_partial else None
        if tag is not None:
            if selection == "semver":
                if tag.count("{version}") != 1:
                    _fail(f"{where}.tag must contain exactly one {{version}} placeholder")
                placeholders = re.findall(r"\{([^{}]+)\}", tag)
                if any(token != "version" for token in placeholders):
                    _fail(f"{where}.tag supports only the {{version}} placeholder")
                if "{{" in tag or "}}" in tag:
                    _fail(f"{where}.tag contains malformed placeholders")
            elif not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag):
                _fail(f"{where}.tag must be a valid literal OCI tag for rolling selection")
            result["tag"] = tag
    else:
        internal = raw.get("internal", False)
        if not isinstance(internal, bool):
            _fail(f"{where}.internal must be a boolean")
        if internal:
            result["internal"] = True
        repository = (
            _nonempty(raw.get("repository"), f"{where}.repository")
            if "repository" in raw or not allow_partial else None
        )
        if repository is not None:
            if not _REPOSITORY.fullmatch(repository) or ".." in repository.split("/"):
                _fail(f"{where}.repository must be an OWNER/REPOSITORY GitHub name")
            result["repository"] = repository
        for key, suffix in (("release_tag", None), ("asset", ".whl")):
            if key not in raw and allow_partial:
                continue
            result[key] = _version_template(raw.get(key), f"{where}.{key}", suffix=suffix)
        # `label` is OPTIONAL (KI-256): it names the image label a build writes, and a
        # wheel no image installs has none to give. Required-ness here would make
        # `cmru versions drift`'s own "declares no label" SKIPPED branch unreachable.
        # A label that IS given is still validated as an image label name.
        label = _nonempty(raw.get("label"), f"{where}.label") if "label" in raw else None
        if label is not None:
            if not _LABEL_NAME.fullmatch(label):
                _fail(
                    f"{where}.label must be an image label name (letters, digits, '.', '_', '-')"
                )
            result["label"] = label
    _validate_auth_fields(result, where, allow_partial=allow_partial)
    return result


def _validate_auth_fields(raw: dict, where: str, *, allow_partial: bool) -> None:
    names = ("token_env", "username_env", "password_env")
    for name in names:
        value = raw.get(name)
        if value is not None and not _ENV_NAME.fullmatch(_nonempty(value, f"{where}.{name}")):
            _fail(f"{where}.{name} must name an environment variable")
    token, username, password = (raw.get(name) for name in names)
    if not allow_partial and bool(username) != bool(password):
        _fail(f"{where}.username_env and .password_env must be set together")
    if token is not None and (username is not None or password is not None):
        _fail(f"{where}: use token_env or username_env/password_env, not both")


def _resolved(
    raw: object, where: str, *, target_sources: Mapping[str, dict] | None = None,
    validate_target_internal: bool = True,
) -> dict:
    if not isinstance(raw, dict):
        _fail(f"{where} must be a table")
    _keys(
        raw,
        {
            "version", "resolved_at", "age_cutoff", "age_window_days", "record_digest",
            "digest_reason", "internal", "resolved_regime", "sources", "provenance",
        },
        where,
    )
    if "resolved_regime" in raw and (
        not isinstance(raw["resolved_regime"], str)
        or raw["resolved_regime"] not in _RESOLVED_REGIMES
    ):
        _fail(f"{where}.resolved_regime must be one of: dev-build, released")
    version = _nonempty(raw.get("version"), f"{where}.version")
    resolved_at = _nonempty(raw.get("resolved_at"), f"{where}.resolved_at")
    age_cutoff = _nonempty(raw.get("age_cutoff"), f"{where}.age_cutoff")
    try:
        parsed_at = datetime.fromisoformat(resolved_at.replace("Z", "+00:00"))
    except ValueError:
        _fail(f"{where}.resolved_at must be an ISO timestamp")
    if parsed_at.tzinfo is None:
        _fail(f"{where}.resolved_at must include a timezone")
    if not isinstance(raw.get("sources"), dict) or not raw["sources"]:
        _fail(f"{where}.sources must be a non-empty table")
    for source_type, source_result in raw["sources"].items():
        if source_type not in SOURCE_FIELDS or not isinstance(source_result, dict):
            _fail(f"{where}.sources.{source_type} must be a supported source table")
        # A GitHub Release wheel records the release tag, the asset name, its URL
        # and the digest read from the release's own sidecar (KI-250); every other
        # kind keeps the tag/digest vocabulary it always had.
        allowed = {"version", "released_at", "age_source", "tag", "digest"} | (
            {"asset", "url", "sha256"} if source_type == "github-release" else set()
        )
        _keys(source_result, allowed, f"{where}.sources.{source_type}")
        _nonempty(source_result.get("version"), f"{where}.sources.{source_type}.version")
        released_at = _nonempty(source_result.get("released_at"), f"{where}.sources.{source_type}.released_at")
        try:
            parsed_release = datetime.fromisoformat(released_at.replace("Z", "+00:00"))
        except ValueError:
            _fail(f"{where}.sources.{source_type}.released_at must be an ISO timestamp")
        if parsed_release.tzinfo is None:
            _fail(f"{where}.sources.{source_type}.released_at must include a timezone")
        _nonempty(source_result.get("age_source"), f"{where}.sources.{source_type}.age_source")
        if "tag" in source_result:
            _nonempty(source_result["tag"], f"{where}.sources.{source_type}.tag")
        if "digest" in source_result:
            digest = _nonempty(source_result["digest"], f"{where}.sources.{source_type}.digest")
            if source_type != "oci" or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                _fail(f"{where}.sources.{source_type}.digest must be a sha256 OCI digest")
        if source_type == "github-release":
            for key in ("asset", "url", "sha256"):
                if key not in source_result:
                    _fail(
                        f"{where}.sources.github-release must record {key}: the release tag, the "
                        "asset it names, and the digest that asset's sidecar states"
                    )
            _nonempty(source_result["asset"], f"{where}.sources.github-release.asset")
            _https_url(source_result["url"], f"{where}.sources.github-release.url")
            if not re.fullmatch(r"[0-9a-f]{64}", _nonempty(
                source_result["sha256"], f"{where}.sources.github-release.sha256",
            )):
                _fail(
                    f"{where}.sources.github-release.sha256 must be 64 lowercase hex digits "
                    "(the wheel's own digest, not an OCI digest reference)"
                )
    provenance = raw.get("provenance")
    if provenance is not None and not isinstance(provenance, str):
        _fail(f"{where}.provenance must be a string")
    try:
        cutoff = datetime.fromisoformat(age_cutoff.replace("Z", "+00:00"))
    except ValueError:
        _fail(f"{where}.age_cutoff must be an ISO timestamp")
    if cutoff.tzinfo is None:
        _fail(f"{where}.age_cutoff must include a timezone")
    # Optional on read: a record written by a release before KI-229's follow-up
    # carries no window, and its reader must keep accepting it.
    window = raw.get("age_window_days")
    if window is not None and (
        not isinstance(window, int) or isinstance(window, bool) or window < 0
    ):
        _fail(f"{where}.age_window_days must be an integer >= 0 (0 = no minimum age)")
    internal = raw.get("internal")
    if internal is not None and not isinstance(internal, bool):
        _fail(f"{where}.internal must be a boolean")
    declared_internal = sorted(
        kind for kind, table in (target_sources or {}).items()
        if kind in _INTERNAL_SOURCE_KINDS and isinstance(table, dict) and table.get("internal") is True
    )
    if validate_target_internal and internal is not None:
        target_where = where.removesuffix(".resolved")
        if internal is True and not declared_internal:
            _fail(
                f"{where}.internal = true has no source table declaring it internal: `internal` is "
                f"declared by a .oci or .github-release source table (set {target_where}.oci.internal "
                f"= true or {target_where}.github-release.internal = true), or the zero age window "
                "is derived from nothing"
            )
        if internal is False and declared_internal:
            declared = ", ".join(f"{target_where}.{kind}" for kind in declared_internal)
            _fail(
                f"{where}.internal = false disagrees with {declared}.internal = true"
            )
    record_digest = raw.get("record_digest")
    digest_reason = raw.get("digest_reason")
    if record_digest is not None and not isinstance(record_digest, bool):
        _fail(f"{where}.record_digest must be a boolean")
    if record_digest is not None and "oci" not in raw["sources"]:
        _fail(f"{where}.record_digest is supported only for OCI sources")
    if record_digest is False:
        _nonempty(digest_reason, f"{where}.digest_reason")
    elif digest_reason is not None:
        _fail(f"{where}.digest_reason requires record_digest = false")
    return copy.deepcopy(raw)


def parse_versions_section(raw: object, where: str, *, allow_partial: bool = False) -> dict:
    """Validate and copy a root or project ``[versions]`` document.

    Empty/missing sections are represented as an empty mapping. The resolver
    applies the documented 14-day policy only after root/project merging.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        _fail(f"{where} must be a table")
    _keys(raw, {"age_window_days", "targets", "outputs", "discovery"}, where)
    result: dict = {}
    if "age_window_days" in raw:
        days = raw["age_window_days"]
        if not isinstance(days, int) or isinstance(days, bool) or days <= 0:
            _fail(f"{where}.age_window_days must be a positive integer")
        result["age_window_days"] = days
    discovery = raw.get("discovery", {})
    clean_discovery = _discovery(discovery, f"{where}.discovery")
    if clean_discovery:
        result["discovery"] = clean_discovery
    targets = raw.get("targets", {})
    if not isinstance(targets, dict):
        _fail(f"{where}.targets must be a table")
    clean_targets: dict[str, dict] = {}
    for target_id, target_raw in targets.items():
        target_where = f"{where}.targets.{target_id}"
        if not isinstance(target_id, str) or not _IDENTIFIER.fullmatch(target_id) or ".." in target_id:
            _fail(f"{where}.targets keys must be simple target identifiers")
        if not isinstance(target_raw, dict):
            _fail(f"{target_where} must be a table")
        _keys(
            target_raw,
            {"mode", "constraint", "version", "reason", "expires", "resolved", "age_window_days", *SOURCE_FIELDS},
            target_where,
        )
        # KI-229: a target's own window overrides the project's, and 0 means "no
        # minimum age: record the digest only". It is deliberately per-target and
        # never inherited downwards, so one own-artifact target cannot weaken any
        # other target's policy.
        target_days = target_raw.get("age_window_days")
        if target_days is not None:
            if not isinstance(target_days, int) or isinstance(target_days, bool) or target_days < 0:
                _fail(f"{target_where}.age_window_days must be an integer >= 0 (0 = no minimum age)")
        mode = target_raw.get("mode")
        if mode is not None and mode not in {"aligned", "single"}:
            _fail(f"{target_where}.mode must be one of: aligned, single")
        constraint = target_raw.get("constraint")
        if constraint is not None:
            constraint = _nonempty(constraint, f"{target_where}.constraint")
            try:
                validate_constraint(constraint)
            except RegistryError as exc:
                _fail(f"{target_where}.constraint: {exc}")
        source_types = [name for name in SOURCE_FIELDS if name in target_raw]
        if not source_types and not allow_partial:
            _fail(f"{target_where} must declare at least one source table (.npm, .pypi, .go, or .oci)")
        if not allow_partial and (mode is None or constraint is None):
            _fail(f"{target_where} requires mode and constraint")
        if not allow_partial and mode == "aligned" and len(source_types) < 2:
            _fail(f"{target_where}.mode = 'aligned' requires at least two source tables")
        if not allow_partial and mode == "single" and len(source_types) != 1:
            _fail(f"{target_where}.mode = 'single' requires exactly one source table")
        version = target_raw.get("version")
        reason = target_raw.get("reason")
        if version is not None:
            version = _nonempty(version, f"{target_where}.version")
            if reason is None:
                _fail(f"{target_where}.reason is required with an exact version override")
            reason = _nonempty(reason, f"{target_where}.reason")
            if constraint is not None and not version_satisfies(version, constraint):
                _fail(f"{target_where}.version {version!r} does not satisfy constraint {constraint!r}")
        elif reason is not None and not allow_partial:
            _fail(f"{target_where}.reason requires an exact version override")
        elif reason is not None:
            reason = _nonempty(reason, f"{target_where}.reason")
        expires = target_raw.get("expires")
        if expires is not None:
            if version is None and not allow_partial:
                _fail(f"{target_where}.expires requires an exact version override")
            if not isinstance(expires, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", expires):
                _fail(f"{target_where}.expires must be an ISO date")
            try:
                date.fromisoformat(expires)
            except ValueError:
                _fail(f"{target_where}.expires must contain a valid ISO date")
        clean = {
            **({"mode": mode} if mode is not None else {}),
            **({"constraint": constraint} if constraint is not None else {}),
            **({"version": version} if version is not None else {}),
            **({"reason": reason} if reason is not None else {}),
            **({"expires": expires} if expires is not None else {}),
            **({"age_window_days": target_days} if target_days is not None else {}),
        }
        for source_type in source_types:
            clean[source_type] = _source(
                target_raw[source_type], source_type, f"{target_where}.{source_type}",
                allow_partial=allow_partial,
            )
        oci = clean.get("oci")
        if isinstance(oci, dict) and oci.get("selection", "semver") == "rolling":
            if source_types != ["oci"]:
                _fail(f"{target_where}.oci.selection = 'rolling' requires an OCI-only target")
            if mode not in {None, "single"}:
                _fail(f"{target_where}.oci.selection = 'rolling' requires mode = 'single'")
            if constraint is not None and constraint != "*":
                _fail(f"{target_where}.oci.selection = 'rolling' requires constraint = '*'")
            if version is not None:
                _fail(f"{target_where}.oci.selection = 'rolling' does not support exact version overrides")
        if "resolved" in target_raw:
            clean["resolved"] = _resolved(
                target_raw["resolved"], f"{target_where}.resolved",
                target_sources={kind: clean[kind] for kind in SOURCE_FIELDS if kind in clean},
                validate_target_internal=not allow_partial,
            )
        clean_targets[target_id] = clean
    result["targets"] = clean_targets

    outputs = raw.get("outputs", {})
    if not isinstance(outputs, dict):
        _fail(f"{where}.outputs must be a table")
    clean_outputs: dict[str, dict] = {}
    for output_id, output_raw in outputs.items():
        output_where = f"{where}.outputs.{output_id}"
        if not isinstance(output_id, str) or not _IDENTIFIER.fullmatch(output_id) or ".." in output_id:
            _fail(f"{where}.outputs keys must be simple output identifiers")
        if not isinstance(output_raw, dict):
            _fail(f"{output_where} must be a table")
        _keys(output_raw, {"template", "path", "dated_path"}, output_where)
        template = (
            _nonempty(output_raw.get("template"), f"{output_where}.template")
            if "template" in output_raw or not allow_partial else None
        )
        path = (
            _nonempty(output_raw.get("path"), f"{output_where}.path")
            if "path" in output_raw or not allow_partial else None
        )
        dated_path = (
            _nonempty(output_raw.get("dated_path"), f"{output_where}.dated_path")
            if "dated_path" in output_raw or not allow_partial else None
        )
        if dated_path is not None and "{date}" not in dated_path:
            _fail(f"{output_where}.dated_path must contain a {{date}} placeholder")
        for label, candidate in (("template", template), ("path", path), ("dated_path", dated_path)):
            if candidate is not None and (candidate.startswith("/") or ".." in candidate.split("/")):
                _fail(f"{output_where}.{label} must stay within the project directory")
        clean_outputs[output_id] = {
            **({"template": template} if template is not None else {}),
            **({"path": path} if path is not None else {}),
            **({"dated_path": dated_path} if dated_path is not None else {}),
        }
    result["outputs"] = clean_outputs
    return result


def deep_merge_versions(base: dict, overlay: dict) -> dict:
    """Merge tables recursively and replace all non-table values."""
    merged = copy.deepcopy(base)
    for key, value in overlay.items():
        previous = merged.get(key)
        if isinstance(previous, dict) and isinstance(value, dict):
            merged[key] = deep_merge_versions(previous, value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged
