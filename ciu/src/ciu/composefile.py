"""Compose-template rendering, secret leak prevention, overlay & configfile
generation — CIU v2.

Normative contract: docs/SPEC.md
  S4.17  overlay declares every secret as ``secrets.<name>.file`` (physical path)
         plus configfile mounts
  S4.19  ``expose_env`` secrets injected into the compose process env
  S4.20  warn on declared-but-unconsumed; abort on undeclared reference
  S4.21  compose-template render context replaces secret values with guards;
         any stringify aborts naming the secret + ``secrets:``/``/run/secrets``
  S4.22  leak scan rendered compose text for every resolved value len >= 8
  S4.23  ``--print-context``/logs render secrets as ``<secret:<name>>``
  S5     configfile mounts: render ``[<root>.<svc>.configfile.<name>]`` templates
         with ``secret('<name>')`` as the only path to a secret value
  S8.1   overlay omitted only when no secrets, no configfiles, and no
         governance injections
  S8.2   compose process env = base/os.environ + PWD + COMPOSE_PROFILES +
         expose_env secrets — nothing else
  S8.2a  optional ``env_required = [...]`` per ``[<root>.<service>]``:
         shape-validated (a list of valid env-var-name strings); when
         ``compose_process_env`` is given the stack's ``config``/``root_key``,
         every declared name is checked for presence in the SAME env dict
         it just built (post-materialization, pre-invocation) — never
         against ``os.environ`` alone, since an ``expose_env`` secret value
         (S4.19) never touches the real process environment. All missing
         (service, variable) pairs are collected into ONE error.
  S1.3/S1.4  bind sources handed to the daemon are physical paths
  S15    stack-wide resource governance ([<root>.governance]): overlay
         injects cgroup_parent and explicitly configured memory/CPU/IO
         controls into enumerated services; author-set keys win (S15.3)

This module is standalone: it does NOT import from engine.py or deploy.py.
PyYAML is an existing dependency. ``governance.py`` is a sibling standalone
module (pure logic, no CIU imports) this module delegates governance
resolution/injection-computation to.

The consumed "materialized" interface (produced by the P4 materialize packet)
is ``dict[name, obj]`` where each *obj* exposes:
  - ``.value``  : ``str | None``    — the resolved secret value (None when the
                                      file is referenced in place, e.g. ASK_FILE)
  - ``.file``   : ``pathlib.Path``  — the (logical) secret-file path
  - ``.spec``   : ``SecretSpec``    — the parsed declaration (S4 grammar)
This module only reads those three attributes; it never imports materialize.py.

Public API
----------
SecretLeakError(RuntimeError)
SecretGuard
ConfigFileMount
guard_config(config, specs) -> dict
redact_config(config, specs) -> dict
render_compose(template_path, guarded_config) -> str
leak_scan(rendered_text, materialized) -> None
validate_consumption(compose_yaml_text, declared, *, configfile_mounts=(), hook_consumed=()) -> list[str]
render_configfiles(stack_dir, root_key, config, secret_value_fn) -> list[ConfigFileMount]
generate_overlay(stack_dir, materialized, configfile_mounts, *, repo_root, physical_root, compose_yaml_text, governance, image_revisions) -> Path | None
compose_process_env(specs, materialized, *, base, compose_profiles, config, root_key) -> dict
resolve_env_required(root) -> dict[str, list[str]]
check_env_required(env_required, env) -> None
compose_file_args(stack_dir, overlay_path, *, mode_overlays=()) -> list[str]
mode_overlay_target(template_name) -> str           (CIU-249 mode artifact path)
write_rendered_mode_overlay(stack_dir, name, text) -> str  (CIU-249)
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

import yaml

from . import governance as governance_mod
from .config_constants import (
    CIU_COMPOSE_OUTPUT,
    MACHINE_DIR,
    OVERLAY_NAME,
    RENDERED_SUBDIR,
)
from .config_model import render_jinja2_text
from .paths import to_physical_path
from .secrets.directives import SecretSpec


# ---------------------------------------------------------------------------
# Leak error
# ---------------------------------------------------------------------------

class SecretLeakError(RuntimeError):
    """Raised when a secret value would be (or was) exposed in plaintext.

    Carries the secret *name* only — never the value (S4.22/S4.23).
    """


# ---------------------------------------------------------------------------
# SecretGuard (S4.21)
# ---------------------------------------------------------------------------

def _leak_message(name: str) -> str:
    """Standard guidance pointing the author at the sanctioned secret paths."""
    return (
        f"[S4.21] secret '{name}' must not be stringified in a compose/hook "
        f"context. Declare consumption with `secrets: [{name}]` and read it at "
        f"`/run/secrets/{name}` inside the container, or embed it in a "
        f"configfile template via `secret('{name}')` (S5.4)."
    )


class SecretGuard:
    """Stand-in for a resolved secret value in compose-template / hook contexts.

    Wraps the secret *name* (never the value). Every path by which a value
    could be turned into text — ``str()``, ``repr()``, ``format()``/f-strings,
    ``markupsafe.__html__``, and equality against a ``str`` — raises
    :class:`SecretLeakError`. In particular Jinja2's ``{{ guard }}`` output
    path calls ``__str__`` (autoescape off, the render path used by
    :func:`render_compose` and :func:`render_configfiles`); under autoescape it
    consults ``__html__`` first. Both are blocked here.

    The guard deliberately remains usable for structural access in templates
    (``{% if app.secrets.pw %}`` truthiness, attribute access on the table) —
    only *materializing it as text* aborts.
    """

    __slots__ = ("_ciu_secret_name",)

    def __init__(self, name: str) -> None:
        # Bypass any future __setattr__ guards; store the name privately.
        object.__setattr__(self, "_ciu_secret_name", name)

    @property
    def secret_name(self) -> str:
        return object.__getattribute__(self, "_ciu_secret_name")

    def _raise(self) -> "NoReturn":  # type: ignore[name-defined]  # noqa: F821
        raise SecretLeakError(_leak_message(self.secret_name))

    # --- every stringification path aborts ---
    def __str__(self) -> str:  # Jinja2 {{ x }} output (autoescape off) hits this
        self._raise()

    def __repr__(self) -> str:
        self._raise()

    def __format__(self, format_spec: str) -> str:  # f"{x}" / "{}".format(x)
        self._raise()

    def __html__(self) -> str:  # Jinja2 {{ x }} under autoescape consults this
        self._raise()

    def __bytes__(self) -> bytes:
        self._raise()

    # --- equality against a str would otherwise leak via comparison probing ---
    def __eq__(self, other: object) -> bool:
        if isinstance(other, str):
            self._raise()
        if isinstance(other, SecretGuard):
            return self.secret_name == other.secret_name
        return NotImplemented

    def __ne__(self, other: object) -> bool:
        result = self.__eq__(other)
        if result is NotImplemented:
            return result
        return not result

    def __hash__(self) -> int:
        # Hash on the name so guards remain usable as dict keys / set members
        # without leaking; this never exposes the value.
        return hash(("ciu-secret-guard", self.secret_name))


# ---------------------------------------------------------------------------
# Locating secrets-table entries via SecretSpec.table_path + name
# ---------------------------------------------------------------------------

def _table_at(config: Mapping[str, Any], dotted_path: str) -> Any:
    """Resolve ``dotted_path`` (e.g. ``redis_core.secrets``) within *config*.

    Returns the node (typically a dict) or ``None`` when any segment is missing
    or a segment is not a mapping.
    """
    node: Any = config
    for part in dotted_path.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    return node


def _replace_entries(config: dict, specs: Iterable[SecretSpec], make_value) -> dict:
    """Deep-copy *config*; replace each secret entry value with ``make_value(name)``.

    The entry is located via ``spec.table_path`` (the dotted path of the
    enclosing ``secrets`` table) + ``spec.name`` (the TOML key). Entries whose
    table or key are absent in *config* are skipped silently — the caller's
    spec list and config originate from the same merged config, so this only
    guards against partial fixtures.
    """
    result = copy.deepcopy(config)
    for spec in specs:
        table = _table_at(result, spec.table_path)
        if isinstance(table, dict) and spec.name in table:
            table[spec.name] = make_value(spec.name)
    return result


def guard_config(config: dict, specs: Iterable[SecretSpec]) -> dict:
    """Deep-copied *config* with every secrets-table entry replaced by a guard.

    S4.21 — the compose-template render context (and hook contexts, S9.3) see
    :class:`SecretGuard` instances in place of the directive strings/inline
    tables. Stringifying any of them aborts the run.

    The replacement targets the *entry value* (located at
    ``spec.table_path`` → ``spec.name``), so non-secret config remains readable.
    """
    return _replace_entries(config, specs, SecretGuard)


def redact_config(config: dict, specs: Iterable[SecretSpec]) -> dict:
    """Deep-copied *config* with every secrets-table entry replaced by a label.

    S4.23 — for ``--print-context`` and logs, each secret renders as the
    literal string ``<secret:<name>>``; plaintext values never appear.
    """
    return _replace_entries(config, specs, lambda name: f"<secret:{name}>")


# ---------------------------------------------------------------------------
# render_compose (S4.21)
# ---------------------------------------------------------------------------

def render_compose(
    template_path: Path | str,
    guarded_config: dict,
    ciu_context: dict | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Render the compose template with the *guarded* config.

    S4.21 — context is ``{**guarded_config, 'env': dict(os.environ)}``. A
    template that materializes a guard (``{{ app.secrets.pw }}``) raises
    :class:`SecretLeakError` via the guard's ``__str__``.

    *ciu_context* (S3.12 / CIU-44): when given, the deployment-selection facts
    are exposed to the template as ``ciu``; omitted otherwise, so ``ciu.*``
    references outside a deployment render fail loudly.

    V8-PREP-6 / S7.5d — when *ciu_context* carries an ``instances`` entry
    (populated by :func:`render_configfiles` as a side effect of resolving
    O1's service-level default; see that function's docstring for why the
    injection happens there rather than here), it is a ``{service: N}`` map
    of every service with a resolved ``instances`` count > 1. Immediately
    after a successful render, :func:`_check_instance_service_keys` asserts
    the rendered compose text actually enumerates ``<service>-1``..
    ``<service>-N`` for each such service and does NOT also emit a bare
    ``<service>`` key — the duplicate-mount trap named in
    docs/CIU-V8-TESTING-GATE-PROPOSAL.md §1.19, where a compose template that
    forgets to loop would otherwise silently mount every instance's
    configfile onto ONE shared container. A ``ciu_context`` carrying no
    ``instances`` entry (the overwhelming common case: no service anywhere
    declared one) skips this check entirely, as does a compose render
    outside a deployment render (``ciu_context=None``).

    Jinja2 ``TemplateError``s surface wrapped with the source filename for
    diagnostics; ``SecretLeakError`` propagates unchanged.
    """
    from jinja2 import TemplateError

    template_path = Path(template_path)
    raw = template_path.read_text(encoding="utf-8")
    context = {
        **guarded_config,
        "env": dict(os.environ if environ is None else environ),
    }
    if ciu_context is not None:
        # S3.12: MERGE into the config's own [ciu] table (never replace it —
        # workspace switches like auto_connect_network live there); CIU's own
        # fact keys (`selected_profiles`, `deployed_stacks`, and now
        # `instances` — V8-PREP-6) are reserved.
        merged_ciu = dict(context.get("ciu") or {})
        merged_ciu.update(ciu_context)
        # CIU-74 / S7.5b: `ciu.instances` must always be a defined mapping
        # (empty when nothing fans out) so the sanctioned `'svc' in
        # ciu.instances` idiom stays legal under render_jinja2_text's
        # StrictUndefined instead of raising on an undefined name.
        merged_ciu.setdefault("instances", {})
        context["ciu"] = merged_ciu
    try:
        rendered = render_jinja2_text(raw, context)
    except SecretLeakError:
        # The guard fired inside the render — propagate the precise leak error
        # instead of burying it as a generic template failure.
        raise
    except TemplateError as exc:
        # Jinja wraps the guard's SecretLeakError? It does not: the guard raises
        # a plain RuntimeError subclass that Jinja propagates as-is. Other
        # template errors are annotated with the source file.
        raise TemplateError(
            f"Failed to render compose template {template_path}: {exc}"
        ) from exc

    if ciu_context is not None:
        instances_map = context["ciu"].get("instances")
        if instances_map:
            _check_instance_service_keys(rendered, instances_map)

    return rendered


def _check_instance_service_keys(
    compose_yaml_text: str, instances_map: Mapping[str, int]
) -> None:
    """V8-PREP-6 (O3) — refuse the duplicate-mount trap at its source.

    For every ``{service: N}`` entry (``render_configfiles`` only ever injects
    entries where N > 1), the rendered compose document must contain exactly
    the instance-indexed keys ``<service>-1``..``<service>-N`` and must NOT
    also contain a bare ``<service>`` key. Declaring ``instances`` (service-
    level or configfile-level, O1) but rendering a bare compose key means
    every instance's configfile mount targets the SAME single container —
    later mounts silently winning over earlier ones.

    This is deliberately narrower than — and the OPPOSITE direction of —
    :func:`_configfile_mount_services`'s existing S5.3 ``[WARN]``, which
    fires when a configfile selector names a service the rendered compose
    does not have at all; that check is untouched by this one. This function
    never runs for a service absent from *instances_map*, so an ordinary
    single-instance service with a numeric-looking name is never touched.
    """
    compose_services = set(_compose_service_blocks(compose_yaml_text))
    for service_name, count in instances_map.items():
        expected = [f"{service_name}-{i}" for i in range(1, count + 1)]
        bad = service_name in compose_services or any(
            key not in compose_services for key in expected
        )
        if not bad:
            continue
        found = sorted(
            s for s in compose_services
            if s == service_name or s.startswith(f"{service_name}-")
        )
        prefix = (
            f"[S7.5d] service '{service_name}' declares instances={count} "
            f"(V8-PREP-6): the rendered compose must enumerate {expected} "
            f"and must NOT also contain a bare '{service_name}' service "
            "(the duplicate-mount trap -- every instance would otherwise "
            "share ONE container, only the last instance's mount taking "
            f"effect). Found instead: {found}. "
        )
        suffix = (
            "Loop the compose template as '{% for i in range(1, "
            "ciu.instances." + service_name + " + 1) %}' naming '"
            + service_name + "-{{ i }}'."
        )
        raise ValueError(prefix + suffix)


# ---------------------------------------------------------------------------
# leak_scan (S4.22)
# ---------------------------------------------------------------------------

def leak_scan(rendered_text: str, materialized: Mapping[str, Any]) -> None:
    """Abort if any resolved secret value appears in *rendered_text* (S4.22).

    For every materialized secret, substring-search its ``.value`` in the
    rendered compose text (and overlay) — both in the raw text and in a
    whitespace-collapsed copy, so a value split across a YAML line fold
    (``>``/``|`` blocks insert ``\\n`` + indent) is still caught for values
    that themselves contain no whitespace (all generated tokens).

    Scope per S4.22 (accepted limitations, defense-in-depth only — the
    primary barrier is the S4.21 guard that keeps values out of the template
    context entirely): values shorter than 8 characters are skipped, and
    encoded forms (base64/url-encoding) are not searched. ``None`` values
    (``ASK_FILE`` referenced in place) are skipped. A hit raises
    :class:`SecretLeakError` naming the secret **only**.
    """
    collapsed = re.sub(r"\s+", "", rendered_text)
    for name, obj in materialized.items():
        value = getattr(obj, "value", None)
        if value is None:
            continue
        if not isinstance(value, str):
            value = str(value)
        if len(value) < 8:
            continue
        haystacks = (rendered_text,) if re.search(r"\s", value) else (rendered_text, collapsed)
        if any(value in h for h in haystacks):
            raise SecretLeakError(
                f"[S4.22] plaintext value of secret '{name}' leaked into the "
                f"rendered compose output. Consume it via `secrets: [{name}]` "
                f"and `/run/secrets/{name}`, or a configfile `secret('{name}')`."
            )


# ---------------------------------------------------------------------------
# validate_consumption (S4.20)
# ---------------------------------------------------------------------------

def _service_secret_names(service_block: Any) -> list[str]:
    """Extract secret names from one service's ``secrets:`` entry.

    Recognizes both compose forms (S4.17):
      - short  : ``secrets: [name, ...]``
      - long   : ``secrets: [{source: name, target: ...}, ...]``
    Unrecognized shapes are ignored (compose itself rejects them).
    """
    names: list[str] = []
    if not isinstance(service_block, Mapping):
        return names
    secrets = service_block.get("secrets")
    if not isinstance(secrets, list):
        return names
    for entry in secrets:
        if isinstance(entry, str):
            names.append(entry)
        elif isinstance(entry, Mapping) and "source" in entry:
            src = entry["source"]
            if isinstance(src, str):
                names.append(src)
    return names


def validate_consumption(
    compose_yaml_text: str,
    declared: set[str],
    *,
    configfile_mounts: Iterable["ConfigFileMount"] = (),
    hook_consumed: Iterable[str] = (),
) -> list[str]:
    """Cross-check secret consumption against *declared* names (S4.20).

    Parses *compose_yaml_text*, collects every ``services.*.secrets`` reference
    (short and long form). A reference to a name not in *declared* raises
    ``ValueError`` tagged ``[S4.20]``. Also counts secrets consumed by S5
    configfiles and secrets explicitly marked as hook-consumed. Returns the
    sorted list of declared names consumed by no channel (the caller emits the
    S4.20 warning).
    """
    doc = yaml.safe_load(compose_yaml_text)
    services = {}
    if isinstance(doc, Mapping):
        svc = doc.get("services")
        if isinstance(svc, Mapping):
            services = svc

    consumed: set[str] = set()
    for service_name, block in services.items():
        for ref in _service_secret_names(block):
            if ref not in declared:
                raise ValueError(
                    f"[S4.20] service '{service_name}' references undeclared "
                    f"secret '{ref}'. Declare it in a `secrets` table under the "
                    f"stack root key, or remove the reference."
                )
            consumed.add(ref)

    for mount in configfile_mounts:
        for name in mount.consumed_secrets:
            if name not in declared:
                raise ValueError(
                    f"[S4.20] configfile '{mount.service}.{mount.name}' references "
                    f"undeclared secret '{name}'. Declare it in a `secrets` table "
                    "under the stack root key."
                )
            consumed.add(name)

    for name in hook_consumed:
        if name not in declared:
            raise ValueError(
                f"[S4.20] hook consumption marker references undeclared secret "
                f"'{name}'. Declare it in a `secrets` table under the stack root key."
            )
        consumed.add(name)

    return sorted(declared - consumed)


# ---------------------------------------------------------------------------
# Configfile rendering (S5)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ConfigFileMount:
    """A rendered configfile and where it mounts (S5).

    Attributes
    ----------
    service        : the service name (``[<root>.<service>.configfile.<name>]``).
    name           : the configfile name (``<cfgname>``).
    rendered_path  : path of the rendered file under ``.ciu/rendered/<service>/``,
                      mirroring ``target``'s own directory structure (S5.3a) —
                      e.g. target ``/etc/app/config.toml`` renders to
                      ``.ciu/rendered/<service>/etc/app/config.toml``. The
                      overlay mounts ``rendered_path.parent`` (the staging
                      directory), not this file directly — see S5.3a.
    target         : absolute container path this configfile represents
                      (S5.3); the overlay mount actually covers its parent
                      directory, shared with any other configfile for the
                      same service targeting the same directory.
    mode           : octal mode string, default ``"0440"`` (S5.1).
    consumed_secrets: secret names read by this template via ``secret()``
                      (S4.20/S5.4).
    """

    service: str
    name: str
    rendered_path: Path
    target: str
    mode: str = "0440"
    consumed_secrets: tuple[str, ...] = ()


def _make_secret_fn(secret_value_fn, declared_names: set[str]):
    """Wrap *secret_value_fn* with the S5.4 unknown-name guard.

    Returns a ``secret(name) -> str`` callable for configfile templates. Unknown
    names (not in *declared_names*) raise ``ValueError`` tagged ``[S5.4]`` before
    *secret_value_fn* is consulted.
    """

    def secret(name: str) -> str:
        if name not in declared_names:
            raise ValueError(
                f"[S5.4] configfile template requested secret('{name}') but no "
                f"such secret is declared in the stack's `secrets` tables. "
                f"Declared: {sorted(declared_names)}."
            )
        return secret_value_fn(name)

    return secret


def _load_jsonschema():
    """Import the optional ``jsonschema`` dependency (S5.7); fail-loud if absent.

    The import is deliberately local and lazy: when no configfile entry
    declares a ``schema`` key, this function is never called and the library
    is never imported. When a declared schema cannot be validated because the
    extra is missing, the run fails with a tagged error pointing at
    ``ciu[schema]`` — never a silent skip.
    """
    try:
        import jsonschema
    except ImportError:
        raise ValueError(
            "[S5.7] configfile schema validation requires the optional "
            "'jsonschema' dependency. Install it with: pip install 'ciu[schema]'"
        ) from None
    return jsonschema


def _validate_rendered_configfile_schema(
    *,
    rendered_text: str,
    schema_path: Path,
    out_path: Path,
    service: str,
    cfg_name: str,
) -> None:
    """S5.7 — validate a rendered configfile against the app's JSON schema.

    The consumer's schema is opaque input: CIU performs no schema authoring,
    defaulting, or coercion. v1 validates TOML targets only: the rendered
    bytes are parsed with ``tomllib`` and validated against the schema (JSON
    Schema Draft 2020-12, via the optional ``jsonschema`` extra).

    On any violation the run fails with a tagged ``ValueError`` naming the
    service, the configfile (with its per-instance suffix when ``instances >
    1``), and the offending KEY PATH (jsonschema's ``absolute_path`` joined
    with '.'); the invalid rendered file is removed first, so it can never be
    left behind as consumable by a mount or a later run.
    """
    jsonschema = _load_jsonschema()
    try:
        instance = tomllib.loads(rendered_text)
    except tomllib.TOMLDecodeError as exc:
        out_path.unlink(missing_ok=True)
        raise ValueError(
            f"[S5.7] rendered configfile '{cfg_name}' of service '{service}' "
            f"is not valid TOML, so it cannot be validated against its "
            f"declared schema '{schema_path}' (schema validation covers TOML "
            f"targets only): {exc}"
        ) from exc
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        out_path.unlink(missing_ok=True)
        raise ValueError(
            f"[S5.7] schema file '{schema_path}' declared for configfile "
            f"'{cfg_name}' of service '{service}' is not valid JSON: {exc}"
        ) from exc
    try:
        jsonschema.validate(instance, schema)
    except jsonschema.exceptions.ValidationError as exc:
        out_path.unlink(missing_ok=True)
        key_path = ".".join(str(part) for part in exc.absolute_path)
        raise ValueError(
            f"[S5.7] rendered configfile '{cfg_name}' of service '{service}' "
            f"does not match its declared schema '{schema_path}': key path "
            f"'{key_path}': {exc.message}"
        ) from exc


def _validate_positive_instances(raw: Any, *, where: str) -> int:
    """Shared positive-int validation for any ``instances`` declaration (S5.1).

    Used identically for the pre-existing per-configfile ``instances`` key
    and the new service-level default (V8-PREP-6/O1), so the two can never
    silently accept different shapes of value.
    """
    if not isinstance(raw, int) or isinstance(raw, bool) or raw < 1:
        raise ValueError(
            f"[S5.1] {where}: 'instances' must be a positive integer, got {raw!r}."
        )
    return raw


def _resolve_service_instances(
    root: Mapping,
) -> tuple[dict[str, int], dict[str, int]]:
    """V8-PREP-6 (O1) — resolve every service's declared ``instances`` count.

    *root* is the stack's already-validated ``config[root_key]`` table (the
    caller, :func:`render_configfiles`, only ever calls this after confirming
    it is a ``Mapping`` — this function does not re-check that).

    Reads the optional service-level ``[<root_key>.<service>] instances`` key
    and every ``[<root_key>.<service>.configfile.<name>] instances`` key
    under it, validating each with :func:`_validate_positive_instances` — the
    IDENTICAL rule the pre-existing per-configfile check has always used.

    A declared service-level value and a declared configfile-level value for
    the SAME service that DISAGREE is a refusal naming the service, the
    configfile, and both values — the duplicate-mount trap named in
    docs/CIU-V8-TESTING-GATE-PROPOSAL.md §1.19: the whole point of a single
    declared count is that the two fan-out mechanisms can never quietly
    drift apart.

    Returns ``(service_defaults, resolved)``:

    - *service_defaults*: ``{service_name: N}`` for every service with an
      EXPLICIT service-level declaration. :func:`render_configfiles` uses
      this ONLY to (a) validate agreement against any configfile-level
      value declared for the same service (this function's own disagreement
      refusal, above), and (b) refuse — never silently apply — when a
      configfile under the service omits its own ``instances`` key and this
      default is > 1 (S7.5e's migration-safety refusal; see
      :func:`render_configfiles`'s docstring). A configfile-level value with
      no service-level default present never becomes another sibling
      configfile's default either; that would silently change what an
      omitted key has always meant.
    - *resolved*: ``{service_name: N}`` for every service where SOME
      declaration exists at all — the service-level value when declared,
      otherwise the largest of that service's own configfile-level values
      (a documented, deliberate tie-break for the case — not the intended
      usage pattern, and carrying no dedicated oracle — of two configfiles
      on one service declaring different values with no service-level
      default to reconcile them against). This is the map
      :func:`render_configfiles` filters to N > 1 for ``ciu.instances``
      (O2), and that :func:`_check_instance_service_keys` (O3) checks
      compose enumeration against.
    """
    service_defaults: dict[str, int] = {}
    resolved: dict[str, int] = {}

    for service_name, service_block in root.items():
        if not isinstance(service_block, Mapping):
            continue

        service_raw = service_block.get("instances", None)
        service_value: int | None = None
        if service_raw is not None:
            service_value = _validate_positive_instances(
                service_raw, where=f"service '{service_name}'"
            )
            service_defaults[service_name] = service_value

        configfiles = service_block.get("configfile")
        own_values: list[int] = []
        if isinstance(configfiles, Mapping):
            for cfg_name, cfg in configfiles.items():
                if not isinstance(cfg, Mapping):
                    continue
                cfg_raw = cfg.get("instances", None)
                if cfg_raw is None:
                    continue
                cfg_value = _validate_positive_instances(
                    cfg_raw,
                    where=f"configfile '{cfg_name}' of service '{service_name}'",
                )
                own_values.append(cfg_value)
                if service_value is not None and cfg_value != service_value:
                    raise ValueError(
                        f"[S7.5d] service '{service_name}' declares "
                        f"instances={service_value} but its configfile "
                        f"'{cfg_name}' declares instances={cfg_value} -- a "
                        "service-level default and a configfile-level "
                        "override must agree (V8-PREP-6). Remove the "
                        "configfile-level 'instances' key to inherit the "
                        "service default, or change one so both match."
                    )

        if service_value is not None:
            resolved[service_name] = service_value
        elif own_values:
            resolved[service_name] = max(own_values)

    return service_defaults, resolved


def render_configfiles(
    stack_dir: Path | str,
    root_key: str,
    config: dict,
    secret_value_fn,
    ciu_context: dict | None = None,
) -> list[ConfigFileMount]:
    """Discover and render ``configfile`` sections under each service (S5).

    Discovers ``[<root_key>.<service>.configfile.<cfgname>]`` tables (keys:
    ``template``, ``target``, optional ``mode`` default ``"0440"``,
    optional ``instances`` int, optional ``schema`` path — S5.7). Each
    template (path relative to *stack_dir*) is rendered with a Jinja2 context
    of the **guarded** config (secrets are NOT readable as
    ``{{ root.secrets.x }}``, S4.21 — even here) plus ``env`` and the
    explicit ``secret(name)`` function (S5.4).

    **Dynamic per-instance fan-out (§6):** when a configfile section declares
    ``instances = N`` (integer ≥ 1), ``render_configfiles`` renders the template
    *N* times — once per 1-based index — and emits *N* :class:`ConfigFileMount`
    objects, each with a unique ``name`` (``<cfgname>-<index>``) and unique
    ``service`` (``<service_name>-<index>``). Each render context additionally
    exposes ``instance_index`` (1-based int) and ``instance_id``
    (``"<service>-<index>"``) so templates can produce unique content per
    instance. Single-instance configfiles (no ``instances`` key, or
    ``instances = 1``) behave identically to before this change.

    **Service-level declaration (V8-PREP-6/O1, S7.5d/S7.5e):** a service MAY
    also declare ``[<root_key>.<service>] instances = N`` — a sibling of its
    ``configfile`` table, not inside it. An explicit configfile-level value
    still wins and is unaffected (byte-identical to before this package)
    whenever it AGREES with the service value; a service-level value that
    DISAGREES with a declared configfile-level value is a refusal (see
    :func:`_resolve_service_instances`) — never a silent preference of one
    over the other. A configfile that OMITS its own ``instances`` key does
    **not** silently inherit the service-level value when it is > 1 — see
    S7.5e below; it must either restate the same value explicitly or the
    service must not declare one.

    **S7.5e — migration-safety refusal (added post-review, V8-PREP-6):** a
    configfile that omits its own ``instances`` key, under a service that
    DOES declare an explicit ``instances`` value > 1, is a refusal naming
    the service, the configfile, and the declared value — never a silent
    default application. Before this package, such a configfile had exactly
    ONE way to end up mounted into every compose replica: a single shared
    render, fanned out at overlay time by the pre-existing S5.3 base-
    selector mechanism (:func:`_configfile_mount_services`). Silently
    reinterpreting that same omission as "render N independent times" the
    moment a service declares ``instances`` would be a silent behavior
    change for any existing consumer already shaped this way (this is
    precisely how the ``applications/workers`` test-repo demo looked before
    it was migrated to explicitly restate ``instances`` on its configfile —
    see CHANGES.md's migration note). The remedy is always one of: declare
    the same ``instances`` value explicitly on the configfile (opts into
    the new per-instance render), or don't declare a service-level value at
    all (keeps the configfile a single shared render, fanned out the old
    way).

    **``ciu.instances`` injection (V8-PREP-6/O2):** when *ciu_context* is
    given, this function also resolves the FULL fan-out picture (service-
    level default, or absent that, the largest configfile-level value for
    that service — see :func:`_resolve_service_instances`) and, for every
    service where that resolves to N > 1, MUTATES *ciu_context* in place to
    carry ``{"instances": {service: N, ...}}``. This is deliberately a
    mutation of the CALLER's dict, not a return value: engine.py (this
    package's scope forbids touching it) threads the SAME ``ciu_context``
    object reference into the LATER ``render_compose`` call for this same
    stack render (the pre-existing S3.12 ``selected_profiles``/
    ``deployed_stacks`` channel) — mutating it here is the only way
    ``ciu.instances`` reaches compose templates without a new parameter
    threading through a forbidden file. A service with no resolved N > 1 is
    simply absent — never present with a value of 1. Because engine.py
    reuses ONE ``ciu_context`` object across every stack in a single
    ``ciu up`` invocation, the ``instances`` key is explicitly POPPED (not
    just left unset) when this stack's own resolution is empty, so an
    earlier stack's fan-out counts can never leak into a later stack's
    compose render.

    The result is written to
    ``<stack_dir>/.ciu/rendered/<service[-index]>/<target's own directory
    structure, minus its leading '/'>/<target's own basename>`` (S5.3a;
    parents created) and chmod'd to ``mode``. Mirroring ``target`` this way
    — rather than naming the file after ``cfgname`` — lets
    :func:`generate_overlay` bind-mount the file's parent directory (always
    pre-created here, so it always exists) over ``target``'s parent
    directory, instead of bind-mounting the lone file over the lone target
    path (see S5.3a for why the file-level bind is unsafe).

    Parameters
    ----------
    stack_dir       : the stack directory.
    root_key        : the stack root key (S3.5).
    config          : the merged stack config (UNguarded input; it is guarded
                      internally so the only secret path is ``secret()``).
    secret_value_fn : ``name -> str`` returning a resolved secret value; wrapped
                      with the S5.4 unknown-name guard before exposure.

    Returns
    -------
    list[ConfigFileMount]

    Raises
    ------
    FileNotFoundError : a referenced template does not exist, or a declared
                        ``schema`` file does not exist (S5.7).
    ValueError        : a configfile section is missing ``template``/``target``,
                        or a template calls ``secret()`` with an unknown name,
                        or ``instances`` is not a positive integer, or
                        ``schema`` is not a path / the rendered output or the
                        schema file fails S5.7 validation (tagged ``[S5.7]``,
                        naming the key path).
    """
    from .secrets.directives import discover as _discover

    stack_dir = Path(stack_dir)
    root = config.get(root_key)
    if not isinstance(root, Mapping):
        return []

    # V8-PREP-6/O1: resolve service-level `instances` defaults (and refuse
    # any disagreement with a configfile-level value) BEFORE any secret
    # discovery or rendering — a bad declaration fails immediately, not
    # after work has already started. This ALSO validates every service-
    # level/configfile-level value in the config up front, so the loop below
    # never needs to re-validate an `instances_raw` it already knows is a
    # positive int (see the resolution block for why that's safe).
    service_defaults, resolved_instances = _resolve_service_instances(root)

    # Secrets reachable ONLY via secret(): guard the config so any
    # {{ root.secrets.x }} in a configfile template still aborts (S4.21/S5.4).
    specs = _discover(root_key, config)
    declared_names = {s.name for s in specs}
    guarded = guard_config(config, specs)
    secret_fn = _make_secret_fn(secret_value_fn, declared_names)

    rendered_root = stack_dir / MACHINE_DIR / RENDERED_SUBDIR
    mounts: list[ConfigFileMount] = []
    # S5.3a: staging directories already cleared once in this call (avoid
    # re-clearing — and thus deleting a sibling file this same call just
    # wrote — when multiple configfiles for one service share a target dir).
    cleared_staging_dirs: set[Path] = set()

    for service_name, service_block in root.items():
        if not isinstance(service_block, Mapping):
            continue
        configfiles = service_block.get("configfile")
        if not isinstance(configfiles, Mapping):
            continue
        for cfg_name, cfg in configfiles.items():
            if not isinstance(cfg, Mapping):
                raise ValueError(
                    f"[S5.1] configfile '{cfg_name}' of service '{service_name}' "
                    f"must be a table with `template`/`target` keys."
                )
            template_rel = cfg.get("template")
            target = cfg.get("target")
            mode = cfg.get("mode", "0440")
            instances_raw = cfg.get("instances", None)
            schema_rel = cfg.get("schema", None)

            if not isinstance(template_rel, str) or not template_rel:
                raise ValueError(
                    f"[S5.1] configfile '{cfg_name}' of service '{service_name}' "
                    f"is missing a `template` path (relative to the stack dir)."
                )
            if not isinstance(target, str) or not target:
                raise ValueError(
                    f"[S5.1] configfile '{cfg_name}' of service '{service_name}' "
                    f"is missing a `target` container path."
                )

            # Validate + resolve instance count. V8-PREP-6/O1: an explicit
            # configfile-level value always wins (byte-identical to before
            # this package). `instances_raw`, when not None, is already
            # known valid here — _resolve_service_instances above validated
            # (and would have refused any disagreement for) every
            # service+configfile in this config before this loop started.
            if instances_raw is None:
                # S7.5e (migration-safety refusal, added post-review): the
                # service-level default does NOT silently apply here. Before
                # this package, a configfile omitting `instances` under a
                # multi-instance service had exactly ONE way to end up
                # mounted into every compose replica: a single shared
                # render, fanned out at overlay time by the pre-existing
                # S5.3 base-selector mechanism (_configfile_mount_services).
                # Silently reinterpreting that same omission as "render N
                # independent times" the moment a service declares
                # `instances` is precisely the silent-behavior-change-on-
                # upgrade hazard this whole wave refuses rather than guesses
                # at (repo-root precedence, identity-tuple precedence, and
                # now this) — so an omitted key paired with a declared
                # service default > 1 REFUSES instead of picking a reading.
                default_instances = service_defaults.get(service_name)
                if default_instances is not None and default_instances > 1:
                    raise ValueError(
                        f"[S7.5e] service '{service_name}' declares "
                        f"instances={default_instances} but its configfile "
                        f"'{cfg_name}' has no 'instances' key of its own "
                        "(V8-PREP-6): a configfile can never silently "
                        "inherit the service-level default. Either declare "
                        f"`instances = {default_instances}` explicitly on "
                        "this configfile to opt into the new per-instance "
                        "render, or remove the service-level default if "
                        "this configfile is intentionally a single shared "
                        "render meant to be fanned out by the S5.3 "
                        "base-selector mechanism instead."
                    )
                instance_count = 1
                multi_instance = False
            else:
                instance_count = instances_raw
                multi_instance = instance_count > 1

            # S5.7: optional JSON-schema validation of the RENDERED config.
            # Declaration-shape + file-existence checks happen here, in the
            # same key-validation block as template/target/instances and
            # BEFORE any render; the content validation itself runs after the
            # atomic write (see below).
            if schema_rel is not None:
                if not isinstance(schema_rel, str) or not schema_rel:
                    raise ValueError(
                        f"[S5.1] configfile '{cfg_name}' of service '{service_name}': "
                        f"'schema' must be a file path relative to the stack dir."
                    )
                schema_path = stack_dir / schema_rel
                if not schema_path.exists():
                    raise FileNotFoundError(
                        f"[S5.1] configfile schema file not found for "
                        f"'{service_name}.{cfg_name}': {schema_path}"
                    )
            else:
                schema_path = None

            template_path = stack_dir / template_rel
            if not template_path.exists():
                raise FileNotFoundError(
                    f"[S5.1] configfile template not found for "
                    f"'{service_name}.{cfg_name}': {template_path}"
                )

            raw = template_path.read_text(encoding="utf-8")

            # Render once per instance (1-based indexing)
            for idx in range(1, instance_count + 1):
                consumed_here: set[str] = set()

                def configfile_secret(name: str, _consumed=consumed_here) -> str:
                    value = secret_fn(name)
                    _consumed.add(name)
                    return value

                instance_id = f"{service_name}-{idx}"
                context = {
                    **guarded,
                    "env": dict(os.environ),
                    "secret": configfile_secret,
                    "instance_index": idx,
                    "instance_id": instance_id,
                }
                if ciu_context is not None:
                    merged_ciu = dict(context.get("ciu") or {})
                    merged_ciu.update(ciu_context)
                    # CIU-74 / S7.5b: keep `ciu.instances` always-defined
                    # (see the identical note in render_compose above).
                    merged_ciu.setdefault("instances", {})
                    context["ciu"] = merged_ciu
                rendered_text = render_jinja2_text(raw, context)

                # For multi-instance: use <service>-<idx> and <cfgname>-<idx>
                if multi_instance:
                    effective_service = f"{service_name}-{idx}"
                    effective_name = f"{cfg_name}-{idx}"
                else:
                    effective_service = service_name
                    effective_name = cfg_name

                # S5.3a: mirror the target's own directory structure under
                # the per-service staging root, and name the file after the
                # target's own basename (not cfg_name) — so the whole
                # STAGING DIRECTORY, not the lone file, can be bind-mounted
                # over the target's parent directory (see generate_overlay).
                # A single-file bind whose host source doesn't yet exist gets
                # silently auto-created by Docker as a DIRECTORY, which then
                # breaks the container's config-loading with "Is a
                # directory" — mounting a directory that ciu itself always
                # creates ahead of time (the mkdir below) sidesteps that
                # class of failure entirely.
                target_path = PurePosixPath(target)
                if not target_path.is_absolute():
                    raise ValueError(
                        f"[S5.1] configfile '{cfg_name}' of service '{service_name}' "
                        f"has a non-absolute `target`: {target!r}."
                    )
                staging_dir = rendered_root / effective_service / target_path.parent.relative_to("/")
                out_path = staging_dir / target_path.name
                staging_dir.mkdir(parents=True, exist_ok=True)
                # Stale-file guard: clear any leftover files from a PRIOR
                # render whose target/cfgname has since changed — otherwise
                # they'd persist in the staging dir and get exposed into the
                # container by the directory-level mount below, even though
                # nothing in the current config asked for them.
                if staging_dir not in cleared_staging_dirs:
                    for stray in staging_dir.iterdir():
                        if stray.is_file() or stray.is_symlink():
                            stray.unlink()
                    cleared_staging_dirs.add(staging_dir)
                # Atomic replace (S8.4) — also the only way a SECOND run can
                # overwrite the previous 0440 rendered file without write
                # permission on it (os.replace needs only the directory).
                tmp_path = out_path.with_name(out_path.name + ".tmp")
                tmp_path.write_text(rendered_text, encoding="utf-8")
                os.chmod(tmp_path, int(mode, 8))
                os.replace(tmp_path, out_path)

                # S5.7: validate immediately after the atomic write and BEFORE
                # the mount is emitted — a violation fails the run (the mount
                # is never emitted) and removes the invalid rendered file.
                if schema_path is not None:
                    _validate_rendered_configfile_schema(
                        rendered_text=rendered_text,
                        schema_path=schema_path,
                        out_path=out_path,
                        service=effective_service,
                        cfg_name=effective_name,
                    )

                mounts.append(
                    ConfigFileMount(
                        service=effective_service,
                        name=effective_name,
                        rendered_path=out_path,
                        target=target,
                        mode=mode,
                        consumed_secrets=tuple(sorted(consumed_here)),
                    )
                )

    if ciu_context is not None:
        instances_for_ciu = {
            name: count for name, count in resolved_instances.items() if count > 1
        }
        # V8-PREP-6/O2: engine.py reuses ONE `ciu_context` object across
        # every stack in a single `ciu up` run — the SAME cross-stack-
        # contamination hazard `selected_profiles`/`deployed_stacks` (S3.12)
        # was built to guard against, now recurring for `instances` because
        # this key is threaded through the identical shared object. ALWAYS
        # resolve the key for THIS stack: a FRESH assignment when non-empty
        # (never `setdefault(...).update(...)` / any other accumulate-style
        # write — that would keep a PRIOR stack's service keys alongside
        # this stack's own, not just when this stack has none), POP when
        # empty. Either half done wrong lets an earlier stack's fan-out
        # counts silently leak into a later stack's compose render.
        if instances_for_ciu:
            ciu_context["instances"] = instances_for_ciu
        else:
            ciu_context.pop("instances", None)

    return mounts


# ---------------------------------------------------------------------------
# generate_overlay (S4.17 / S8.1)
# ---------------------------------------------------------------------------

_INSTANCE_SERVICE_RE_TEMPLATE = r"^{base}-([1-9][0-9]*)$"


def _compose_service_blocks(compose_yaml_text: str | None) -> dict[str, Mapping[str, Any]]:
    """Return ``{service_name: rendered_block}`` from a rendered compose document.

    Empty dict when *compose_yaml_text* is falsy/unparseable/service-less.
    Used both to enumerate service names (configfile fan-out, S5.3) and to
    read each service's author-set keys (governance precedence, S15.3).
    """
    if not compose_yaml_text:
        return {}
    doc = yaml.safe_load(compose_yaml_text)
    if not isinstance(doc, Mapping):
        return {}
    services = doc.get("services")
    if not isinstance(services, Mapping):
        return {}
    return {
        str(name): (block if isinstance(block, Mapping) else {})
        for name, block in services.items()
    }

def _configfile_mount_services(base_service: str, compose_services: set[str]) -> list[str]:
    """Resolve one configfile service selector to concrete compose services.

    Exact compose service keys keep the historical behavior. If no exact key
    exists, a base selector fans out to instance-indexed keys named
    ``<base>-1``, ``<base>-2``, ... . With no rendered compose service data we
    preserve the selector as-is for backward compatibility.

    When compose service data IS available but the selector matches neither an
    exact key nor any ``<base>-<N>`` instance, the mount would target a phantom
    service (S5.3). We still preserve the selector (so compose can diagnose the
    bad name) but emit a ``[WARN]`` so the misconfiguration fails loud instead
    of silently producing a file no container receives.
    """
    if base_service in compose_services:
        return [base_service]
    if not compose_services:
        return [base_service]

    pattern = re.compile(
        _INSTANCE_SERVICE_RE_TEMPLATE.format(base=re.escape(base_service))
    )
    matches: list[tuple[int, str]] = []
    for service_name in compose_services:
        m = pattern.match(service_name)
        if m:
            matches.append((int(m.group(1)), service_name))

    if not matches:
        print(
            f"[WARN] configfile selector '{base_service}' matches no rendered "
            f"compose service: no exact key '{base_service}' and no "
            f"'{base_service}-<N>' instance keys exist (S5.3). The mount will "
            "target a phantom service and no container will receive the file. "
            "Check the [<root>.<service>.configfile.*] service name and the "
            "instance index (CIU fans out 1-based: <base>-1, <base>-2, ...).",
            flush=True,
        )
        return [base_service]
    return [service_name for _, service_name in sorted(matches)]


CONFIG_HASH_LABEL = "ciu.configfile.sha256"


def _staging_dir_digest(staging_dir: Path) -> str:
    """SHA-256 over every file under *staging_dir* (relative path + bytes)."""
    h = hashlib.sha256()
    for path in sorted(p for p in Path(staging_dir).rglob("*") if p.is_file()):
        h.update(str(path.relative_to(staging_dir)).encode("utf-8") + b"\0")
        h.update(path.read_bytes() + b"\0")
    return h.hexdigest()


def generate_overlay(
    stack_dir: Path | str,
    materialized: Mapping[str, Any],
    configfile_mounts: Iterable[ConfigFileMount],
    *,
    repo_root: Path | None = None,
    physical_root: Path | None = None,
    compose_yaml_text: str | None = None,
    governance: Mapping[str, Any] | None = None,
    image_revisions: Mapping[str, str] | None = None,
) -> Path | None:
    """Write ``<stack>/.ciu/ciu.compose.overlay.yml`` (the overlay); S4.17/S8.1/S15.

    Builds::

        secrets:
          <name>:
            file: <physical path of the secret file>      # every materialized secret
        services:
          <service-or-expanded-instance>:
            volumes:
              # per (service, target-directory) group (S5.3a) — the STAGING
              # DIRECTORY bound over the target's parent directory, not the
              # rendered file over the target file:
              - type: bind
                source: <physical staging directory>
                target: <target's parent directory>
                read_only: true
            cgroup_parent: ...                             # governance (S15), when enabled
            mem_limit: ...                                # when configured
            mem_reservation: ...                          # when configured
            cpus: ...                                     # when configured
            blkio_config: {                                # device_*/weight only when applicable
              device_read_iops: [...], device_write_iops: [...],
              device_read_bps: [...], device_write_bps: [...],  # S15.15, when nonzero
              weight: ...,                                     # S15.14, when nonzero
            }

    All bind sources are physical paths (S1.3/S1.4) via :func:`to_physical_path`.
    The overlay NEVER contains secret values — only paths.

    *governance* is the stack's already-merged ``[<root>.governance]`` table
    (``None`` when the stack declares no such table at all — the common case,
    fully backward compatible: no computation, no log line). When present, it
    is resolved against :data:`governance.GOVERNANCE_DEFAULTS` (S15.2); when
    ``enabled`` is true, every service enumerated in *compose_yaml_text*
    (except ``exempt_services``) gets ``cgroup_parent`` plus any explicitly
    configured memory, CPU, and IO controls — but only for keys the stack
    author did NOT already set on that service in the rendered base compose
    (S15.3 precedence). ``blkio_config`` carries
    bandwidth caps (S15.15, ``read_bps``/``write_bps``) and a proportional
    weight (S15.14, ``io_weight``) when those are configured non-zero.
    ``mem_min`` (S15.16) is declared intent only — no compose field exists
    for a per-container memory floor, so it is never injected here; it is
    checked against the resolved slice's live properties at deploy time
    (``deploy.governance_slice_preflight``) and, once the container starts,
    injected onto its own transient scope by
    ``deploy.apply_mem_min_injections`` (S15.23) — a separate, post-compose-up
    code path this function has no part in. One summary line is always
    logged when *governance* is not ``None`` (S15.7).

    *image_revisions* (S17.4, CIU-21) is an optional ``{service: revision}``
    map, built by the caller (``engine.py``, already docker-aware) from each
    service's OWN baked ``org.opencontainers.image.revision`` label — never
    from the host tree's current commit. For every entry, ``CIU_IMAGE_REVISION
    =<revision>`` is APPENDED to that service's ``environment`` fragment
    (append-never-clobber, S15.11's precedent — ``environment`` is a MERGE
    key shared with governance's own injections). This injection is
    UNCONDITIONAL: it runs regardless of ``governance.enabled`` and is not
    subject to ``exempt_services`` (governance's ``enabled`` gate above governs
    RESOURCE governance only). A service with no entry in *image_revisions*
    gets no variable — the caller omits services with no baked label rather
    than passing a placeholder.

    Returns the overlay path, or ``None`` when there are no secrets, no
    configfiles, no governance injections, **and** no image revisions (S8.1/
    S15/S17.4 — the overlay is omitted only when there is nothing at all to
    wire).

    *repo_root* / *physical_root* are forwarded to :func:`to_physical_path`;
    when ``None`` they are read from the environment there.
    """
    configfile_mounts = list(configfile_mounts)
    compose_service_blocks = _compose_service_blocks(compose_yaml_text)
    compose_services = set(compose_service_blocks)

    governance_injections: dict[str, dict[str, Any]] = {}
    if governance is not None:
        gov_cfg = governance_mod.resolve_config(governance)
        if gov_cfg["enabled"]:
            # S15.11: resolve the KSM shim to a PHYSICAL path once, up front
            # (bind sources must be host paths, S1.3/S1.4). Repo-relative
            # values resolve against the repo root.
            # S15.18 (CIU-17): an ambient CIU_KSM (set by `ciu up --ksm` /
            # `--no-ksm`) overrides the configured value for this run only.
            ksm_rel = governance_mod.resolve_ksm_optin(
                str(gov_cfg.get("ksm_optin") or "")
            )
            gov_cfg["ksm_optin"] = ksm_rel  # so the S15.7 notes line is honest
            if ksm_rel == governance_mod.BUILTIN_KSM:
                # S15.17 — CIU ships the shim source and builds it on demand
                # into this checkout's .ciu/ksm/. Removes the per-consumer copy
                # of a subtle build artifact that CIU-14 showed goes missing
                # silently. Implicit here so `ciu up` just works; `ciu ksm build`
                # is the explicit form. A cached artifact is reused (and still
                # re-verified), so this is a no-op after the first render.
                from . import ksm as ksm_mod
                if repo_root is None:
                    raise ValueError(
                        "repo_root is required for the builtin KSM source; "
                        "resolve the CIU root before rendering"
                    )
                base = repo_root
                # physical_root=None is the NORMAL call shape (engine.py passes
                # it that way): to_physical_path resolves it from the
                # environment. Resolve it the same way rather than refusing —
                # the build needs it eagerly, but the source of truth is the
                # same one every other bind source here uses.
                phys = physical_root
                if phys is None:
                    env_phys = os.environ.get("PHYSICAL_REPO_ROOT")
                    if not env_phys:
                        raise ValueError(
                            '[S15.17] governance.ksm_optin = "builtin" needs the '
                            "physical repo root to build the shim (the build's "
                            "bind source must be a path the Docker daemon can "
                            "see, S1.3/S1.4), but PHYSICAL_REPO_ROOT is not set "
                            "and none was passed. Run `ciu env generate`, or "
                            "point governance.ksm_optin at a prebuilt .so."
                        )
                    phys = Path(env_phys)
                try:
                    ksm_path = ksm_mod.build(Path(base), phys)
                except ksm_mod.KsmBuildError as exc:
                    raise ValueError(str(exc)) from exc
                gov_cfg["_ksm_optin_source"] = str(
                    to_physical_path(ksm_path, repo_root=repo_root, physical_root=phys)
                )
            elif ksm_rel:
                ksm_path = Path(ksm_rel)
                if not ksm_path.is_absolute():
                    if repo_root is None:
                        raise ValueError(
                            "repo_root is required for a relative KSM source; "
                            "resolve the CIU root before rendering"
                        )
                    base = repo_root
                    ksm_path = base / ksm_path
                physical_ksm_path = to_physical_path(
                    ksm_path, repo_root=repo_root, physical_root=physical_root
                )
                # CIU-15: existence is checked on the LOGICAL path, never the
                # physical one. The physical path is the DOCKER DAEMON's view of
                # the file (S1.3/S1.4); inside a devcontainer it is by definition
                # not resolvable locally, so stat-ing it here fails 100% of the
                # time in precisely the environment this check exists to protect
                # — turning CIU-14's fail-open into an unconditional fail-closed.
                # Both names refer to the same file, and the logical one is the
                # one the operator can actually act on. An external absolute
                # path passes through to_physical_path unchanged (S1.4), so
                # logical == physical there and this remains correct.
                if not ksm_path.is_file():
                    raise ValueError(
                        "[S15.11] governance.ksm_optin is configured as "
                        f"{ksm_rel!r}, but the resolved shim is not an existing "
                        f"file: {ksm_path} (bind source would be "
                        f"{physical_ksm_path}). Build or restore the shim, "
                        "or set governance.ksm_optin = \"\" to disable KSM opt-in."
                    )
                gov_cfg["_ksm_optin_source"] = str(physical_ksm_path)
            governance_injections, gov_notes = governance_mod.build_injections(
                compose_service_blocks, gov_cfg
            )
            print("[GOVERNANCE] enabled — " + "; ".join(gov_notes), flush=True)
        else:
            print(
                "[GOVERNANCE] disabled ([<root>.governance].enabled is false)",
                flush=True,
            )

    if not materialized and not configfile_mounts and not governance_injections and not image_revisions:
        return None

    stack_dir = Path(stack_dir)
    overlay: dict[str, Any] = {}

    if materialized:
        secrets_block: dict[str, Any] = {}
        for name, obj in materialized.items():
            phys = to_physical_path(
                Path(obj.file), repo_root=repo_root, physical_root=physical_root
            )
            secrets_block[name] = {"file": str(phys)}
        overlay["secrets"] = secrets_block

    services: dict[str, Any] = {}

    if configfile_mounts:
        # S5.3a: bind-mount each configfile's STAGING DIRECTORY (its rendered
        # file's parent — see render_configfiles, which mirrors the target's
        # own directory structure there) over the target's parent directory,
        # rather than bind-mounting the single rendered file over the single
        # target file. A single-file bind mount whose host source doesn't
        # exist yet gets silently auto-created by Docker as a DIRECTORY —
        # which then breaks the container's config loading with "Is a
        # directory" instead of a sane "file not found". The staging
        # directory always exists by the time the overlay is generated
        # (render_configfiles creates it unconditionally before writing), so
        # this class of failure cannot recur. Multiple configfiles for one
        # service that share a target directory naturally consolidate into
        # ONE directory mount here (they share the same staging directory).
        seen_dirs: dict[tuple[str, str], Path] = {}
        for mount in configfile_mounts:
            target_dir = str(PurePosixPath(mount.target).parent)
            staging_dir = Path(mount.rendered_path).parent
            for service_name in _configfile_mount_services(mount.service, compose_services):
                seen_dirs.setdefault((service_name, target_dir), staging_dir)
        for (service_name, target_dir), staging_dir in seen_dirs.items():
            # CIU-15 audit: the paragraph above argues this directory always
            # exists (render_configfiles creates it unconditionally first). That
            # is an invariant held by ARGUMENT; assert it, because the failure it
            # guards is silent — Docker auto-creates a missing bind source rather
            # than refusing, so a broken invariant would surface as a container
            # with an empty config directory, not as an error here.
            #
            # Checked on the LOGICAL path, never on `phys`: `phys` addresses the
            # Docker daemon's namespace and is not resolvable from inside a
            # devcontainer, so stat-ing it would fail unconditionally in DooD —
            # that is exactly the CIU-15 defect, and it is easy to reintroduce
            # here by "improving" this check to use the physical path.
            if not staging_dir.is_dir():
                raise ValueError(
                    f"[S3] configfile staging directory does not exist: "
                    f"{staging_dir} (for service {service_name!r}, target "
                    f"{target_dir}). render_configfiles should have created it; "
                    "refusing to emit a bind mount Docker would silently "
                    "materialise as an empty directory."
                )
            phys = to_physical_path(
                staging_dir, repo_root=repo_root, physical_root=physical_root
            )
            # Long-form mount object: colon/space-safe (the short
            # "src:dst:ro" string form mis-splits on a ':' in either path).
            volume_entry = {
                "type": "bind",
                "source": str(phys),
                "target": target_dir,
                "read_only": True,
            }
            svc = services.setdefault(service_name, {})
            svc.setdefault("volumes", []).append(volume_entry)

        # CIU-147: a bind mount contributes only its PATH to Compose's
        # service-definition hash, so a re-rendered file with changed content
        # left the running container on the old config. Stamp each mounting
        # service with a label holding the content hash of the staging
        # directories it mounts: changed content changes the service
        # definition (Compose recreates exactly that service); identical
        # content keeps the hash and recreates nothing.
        hashes: dict[str, list[tuple[str, str]]] = {}
        for (service_name, target_dir), staging_dir in seen_dirs.items():
            hashes.setdefault(service_name, []).append(
                (target_dir, _staging_dir_digest(staging_dir))
            )
        for service_name, parts in hashes.items():
            digest = hashlib.sha256(
                "\n".join(f"{t}={d}" for t, d in sorted(parts)).encode("utf-8")
            ).hexdigest()
            labels = services.setdefault(service_name, {}).setdefault("labels", {})
            labels[CONFIG_HASH_LABEL] = digest

    if governance_injections:
        for service_name, frag in governance_injections.items():
            svc = services.setdefault(service_name, {})
            for key, value in frag.items():
                # "volumes"/"environment" are LIST keys shared with the
                # configfile mounts above — append, never clobber (S15.11).
                if key in ("volumes", "environment") and isinstance(value, list):
                    svc.setdefault(key, []).extend(value)
                else:
                    svc[key] = value

    if image_revisions:
        # S17.4/CIU-21 — UNCONDITIONAL: independent of governance.enabled and
        # exempt_services (the gate above governs RESOURCE governance only).
        # Append-never-clobber (S15.11 KSM precedent): "environment" is a
        # MERGE key shared with the configfile/governance fragments above.
        for service_name, revision in image_revisions.items():
            svc = services.setdefault(service_name, {})
            svc.setdefault("environment", []).append(
                f"CIU_IMAGE_REVISION={revision}"
            )

    if services:
        overlay["services"] = services

    overlay_path = stack_dir / MACHINE_DIR / OVERLAY_NAME
    overlay_path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(overlay, sort_keys=False, default_flow_style=False)
    # Atomic replace (S8.4): write to a temp sibling, then os.replace.
    tmp_path = overlay_path.with_name(overlay_path.name + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, overlay_path)
    return overlay_path


# ---------------------------------------------------------------------------
# env_required (V8-PREP-7 / S8.2a)
# ---------------------------------------------------------------------------

_ENV_VAR_NAME_RE: re.Pattern[str] = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def resolve_env_required(root: Mapping[str, Any]) -> dict[str, list[str]]:
    """V8-PREP-7 (O1) — shape-validate every declared ``env_required`` list.

    *root* is a stack's ``config[root_key]`` table. Every direct child value
    that is itself a ``Mapping`` and declares an ``env_required`` key is
    treated as a service declaration — the same opportunistic "any Mapping
    child with the key I care about" convention :func:`_resolve_service_instances`
    (V8-PREP-6) already uses for ``instances``. No separate reserved-key list
    is needed: CIU's other reserved stack-level tables (``secrets``, ``hooks``,
    ``governance``, ``env``, ...) never declare an ``env_required`` key of
    their own, so they are silently skipped exactly like a service that
    simply didn't declare one.

    Each declared value must be a ``list`` of non-empty strings, each
    matching ``^[A-Za-z_][A-Za-z0-9_]*$`` (a valid shell/env variable name),
    with no duplicate entries within one service's own list. Any violation
    raises :class:`ValueError` naming the service and the exact bad value —
    never silently coerced, truncated, or skipped.

    Returns ``{service_name: [var, ...]}`` for every service that declared
    ``env_required``; a config with none declared anywhere returns ``{}``
    (O1's "absent -> zero behavior change").
    """
    declared: dict[str, list[str]] = {}
    for service_name, service_block in root.items():
        if not isinstance(service_block, Mapping):
            continue
        raw = service_block.get("env_required", None)
        if raw is None:
            continue
        if not isinstance(raw, list):
            raise ValueError(
                f"[V8-PREP-7] service '{service_name}' declares "
                f"env_required = {raw!r}; expected a list of environment "
                "variable name strings."
            )
        seen: set[str] = set()
        names: list[str] = []
        for item in raw:
            if not isinstance(item, str) or not item:
                raise ValueError(
                    f"[V8-PREP-7] service '{service_name}' env_required "
                    f"entry {item!r} must be a non-empty string."
                )
            if not _ENV_VAR_NAME_RE.match(item):
                raise ValueError(
                    f"[V8-PREP-7] service '{service_name}' env_required "
                    f"entry {item!r} is not a valid environment variable "
                    "name (must match ^[A-Za-z_][A-Za-z0-9_]*$)."
                )
            if item in seen:
                raise ValueError(
                    f"[V8-PREP-7] service '{service_name}' env_required "
                    f"declares '{item}' more than once."
                )
            seen.add(item)
            names.append(item)
        declared[service_name] = names
    return declared


def check_env_required(
    env_required: Mapping[str, Iterable[str]], env: Mapping[str, str]
) -> None:
    """V8-PREP-7 (O2/O3) — collective presence check against *env*.

    *env* MUST be the dict :func:`compose_process_env` itself builds and
    returns (i.e. AFTER secret materialization, IMMEDIATELY BEFORE the
    compose invocation) — never ``os.environ`` or any pre-materialization
    environment. Checking against ``os.environ`` produces false failures for
    a variable supplied only via a secret's ``expose_env`` (S4.19): that
    value is injected only into ``compose_process_env``'s returned dict, it
    never touches the real process environment.

    Collects every missing ``(service, variable)`` pair across ALL declared
    services into ONE :class:`ValueError` — mirroring
    :func:`config_model.expand_env_vars_or_fail`'s collective-error STYLE
    (report everything the caller must fix, not just the first miss) —
    rather than raising on the first miss and stopping. A variable present
    in *env* but set to the empty string counts as missing, the same
    convention ``expand_env_vars_or_fail`` uses.

    A no-op when *env_required* is empty.
    """
    missing: list[str] = []
    for service_name in sorted(env_required):
        for var_name in env_required[service_name]:
            if not env.get(var_name):
                missing.append(f"{service_name}.{var_name}")
    if missing:
        raise ValueError(
            "[V8-PREP-7] Missing required environment variable(s) declared "
            f"via env_required: {', '.join(missing)}.\n"
            "[V8-PREP-7] Run 'ciu env generate' and export the values with "
            "'eval \"$(ciu env print)\"' before running CIU, or confirm any "
            "expose_env secret this variable relies on actually materialized."
        )


# ---------------------------------------------------------------------------
# compose_process_env (S8.2)
# ---------------------------------------------------------------------------

def compose_process_env(
    specs: Iterable[SecretSpec],
    materialized: Mapping[str, Any],
    *,
    base: Mapping[str, str] | None = None,
    compose_profiles: Iterable[str] | None = None,
    config: Mapping[str, Any] | None = None,
    root_key: str | None = None,
) -> dict[str, str]:
    """Build the compose process environment (S8.2) — and nothing more.

    The result is exactly::

        dict(base or os.environ)
        + PWD = <cwd>
        + COMPOSE_PROFILES = ",".join(compose_profiles)   # only when non-empty
        + { spec.expose_env: <value> }                    # per S4.19 expose_env

    No TOML flattening, no other keys (S8.2 — flatten withdrawn). *base* is
    never mutated (a fresh dict is returned).

    The ``expose_env`` value comes from ``materialized[spec.name].value``; if a
    spec declares ``expose_env`` but is not present in *materialized* (or its
    value is ``None``), it is skipped — there is nothing to expose.

    V8-PREP-7 (S8.2a / O1-O3): when *config* and *root_key* are BOTH given,
    every ``[<root_key>.<service>] env_required = [...]`` declaration found
    in ``config[root_key]`` is shape-validated
    (:func:`resolve_env_required`) and then checked for presence
    (:func:`check_env_required`) against the env dict THIS call itself just
    built above — i.e. after secret materialization, immediately before the
    compose invocation this env is built for. Omitting either (or both,
    the default) is a complete no-op — zero behavior change for every
    existing caller. Wiring the real ``ciu up`` pipeline to pass its
    already-merged stack ``config``/``root_key`` here is deferred to the V8
    cutover (docs/BACKLOG-2026-08-24.md — this package's scope forbids
    touching ``engine.py``, the only call site that has both in hand today).
    """
    env: dict[str, str] = dict(base if base is not None else os.environ)
    env["PWD"] = os.getcwd()

    if compose_profiles is not None:
        profiles = [p for p in compose_profiles if p]
        if profiles:
            env["COMPOSE_PROFILES"] = ",".join(profiles)

    for spec in specs:
        if not spec.expose_env:
            continue
        obj = materialized.get(spec.name)
        if obj is None:
            continue
        value = getattr(obj, "value", None)
        if value is None:
            continue
        env[spec.expose_env] = value if isinstance(value, str) else str(value)

    if config is not None and root_key is not None:
        root = config.get(root_key)
        if isinstance(root, Mapping):
            env_required = resolve_env_required(root)
            if env_required:
                check_env_required(env_required, env)

    return env


# ---------------------------------------------------------------------------
# compose_file_args (S8.1)
# ---------------------------------------------------------------------------

def mode_overlay_target(template_name: str) -> str:
    """CIU-249 — the stack-relative path a mode override template renders to.

    A mode's declared template is ``<stack>/<name>`` (``.j2`` or a plain
    compose fragment); its rendered artifact always lands in the stack's own
    ``.ciu/rendered/`` directory so ``reset_service``'s existing teardown
    covers it, and only the file NAME is carried over (a mode template kept in
    a subdirectory still renders into that one directory).
    """
    base = PurePosixPath(template_name.replace("\\", "/")).name
    if base.endswith(".j2"):
        base = base[:-3]
    if not base:
        raise ValueError(
            f"[CIU-249] mode template name {template_name!r} does not name a "
            "file (it becomes the rendered overlay's artifact name)."
        )
    return f"{MACHINE_DIR}/{RENDERED_SUBDIR}/{base}"


def write_rendered_mode_overlay(
    stack_dir: Path | str, template_name: str, rendered_text: str
) -> str:
    """CIU-249 — atomically write one rendered mode overlay; return its ``-f`` path.

    The write is a tmp sibling + ``os.replace`` (S8.4: no partial artifact is
    ever visible to a concurrent compose invocation, exactly like the base
    render's own write).
    """
    relative = mode_overlay_target(template_name)
    target = Path(stack_dir) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(rendered_text, encoding="utf-8")
    os.replace(temporary, target)
    return relative


def compose_file_args(
    stack_dir: Path | str,
    overlay_path: Path | str | None,
    *,
    mode_overlays: Iterable[str] = (),
) -> list[str]:
    """Return the ``-f`` arguments for the compose invocation (S8.1).

    Always ``['-f', 'ciu.compose.yml']``; appends one
    ``['-f', <rendered mode overlay>]`` per entry in *mode_overlays* (CIU-249),
    then ``['-f', '.ciu/ciu.compose.overlay.yml']`` when *overlay_path* is set
    (i.e. the stack has secrets and/or configfiles, S8.1). Paths are relative —
    the engine runs compose with ``cwd = stack_dir``.

    ORDER IS A CONTRACT: a Compose overlay's own keys win over the files before
    it. The consumer's mode overlays therefore merge AFTER the base render and
    BEFORE every CIU-generated fragment, so CIU's materialized secrets,
    configfiles, governance, ownership labels and gitdir mount are never
    silently overridden by a mode template.

    *stack_dir* is accepted for symmetry with the rest of the API and to allow
    future absolute-path emission; the returned paths are relative by design so
    the overlay merge works regardless of where the daemon resolves them.
    """
    args = ["-f", CIU_COMPOSE_OUTPUT]
    for overlay in mode_overlays:
        args += ["-f", overlay]
    if overlay_path is not None:
        args += ["-f", f"{MACHINE_DIR}/{OVERLAY_NAME}"]
    return args
