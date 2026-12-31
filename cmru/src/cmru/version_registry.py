"""Registry metadata readers used by ``cmru versions``.

All providers distinguish an unavailable registry from an empty release list.
Timestamps are carried alongside versions so callers cannot accidentally turn
missing evidence into "nothing newer exists".
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from itertools import groupby
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, Iterator, Mapping


USER_AGENT = "cmru-versions/1"
REQUEST_TIMEOUT_SECONDS = 25
MAX_METADATA_BYTES = 32 * 1024 * 1024
MAX_REGISTRY_ITEMS = 5000
# KI-123: the OCI tag ceiling counts MATCHES, not raw tags. A page is filtered
# against the target template and constraint as it arrives, so a repository that
# lists many thousands of raw tags still resolves a template that matches a few
# dozen (docker.io/library/node lists 9357). The ceiling is on the matched set,
# because that is the set whose manifests this command would fetch.
MAX_OCI_TAG_MATCHES = MAX_REGISTRY_ITEMS

# The mirror warning is deduplicated per resolve (the CLI runs one resolve per
# process), so a sweep across many Docker Hub targets gets one line per reason.
_MANIFEST_FALLBACK_WARNINGS: set[tuple[str, str]] = set()


def reset_request_state() -> None:
    """Reset process-local budget and warning state between resolves and in tests."""
    global _REQUEST_BUDGET
    _REQUEST_BUDGET = None
    _MANIFEST_FALLBACK_WARNINGS.clear()


class RegistryError(RuntimeError):
    """A registry request or its age evidence could not be trusted."""


class RegistryNotFoundError(RegistryError):
    """A registry explicitly returned HTTP 404 for a requested resource."""


class RegistryRateLimitedError(RegistryError):
    """A registry answered HTTP 429 and bounded retries did not clear it.

    ``retry_after`` is the registry's own ``Retry-After`` seconds when it sent
    one; ``window`` is the seconds of the ``ratelimit-*`` window (Docker Hub
    sends ``100;w=3600`` and no ``Retry-After``), so callers can tell the
    operator how long a rerun has to wait.
    """

    def __init__(
        self, message: str, *, retry_after: int | None = None, window: int | None = None,
        url: str | None = None,
    ):
        super().__init__(message)
        self.retry_after = retry_after
        self.window = window
        self.url = url


class RegistryRequestBudgetExceeded(RegistryError):
    """A resolve reached its explicit registry-request ceiling."""

    def __init__(self, budget: int, requests: int, *, message: str | None = None):
        super().__init__(message or f"registry request budget {budget} reached after {requests} request(s)")
        self.budget = budget
        self.requests = requests


class RequestBudget:
    """One resolve's process-local cap for every HTTP hop, redirects, retries, and mirror requests."""

    def __init__(self, limit: int):
        if limit < 1:
            raise ValueError("registry request budget must be a positive integer")
        self.limit = limit
        self.requests = 0

    def start_request(self) -> None:
        if self.requests >= self.limit:
            raise RegistryRequestBudgetExceeded(self.limit, self.requests)
        self.requests += 1


# One process, one resolve: versions.py installs this module-level budget for a
# single command. Both network chokepoints count here, across OCI and other sources.
_REQUEST_BUDGET: RequestBudget | None = None


def install_request_budget(budget: RequestBudget | None) -> None:
    global _REQUEST_BUDGET
    _REQUEST_BUDGET = budget


def request_budget_enabled() -> bool:
    return _REQUEST_BUDGET is not None


def request_count() -> int:
    return _REQUEST_BUDGET.requests if _REQUEST_BUDGET is not None else 0


def _count_registry_request() -> None:
    if _REQUEST_BUDGET is not None:
        _REQUEST_BUDGET.start_request()


# A 429 that carries a short Retry-After is retried; anything longer (or no
# Retry-After at all, as Docker Hub) is surfaced at once, because sleeping for
# a pull-rate window inside one command would only look like a hang.
MAX_RATE_LIMIT_RETRIES = 3
MAX_RETRY_AFTER_SECONDS = 60
_sleep = time.sleep


def _rate_limited(url: str, headers: Mapping[str, str]) -> RegistryRateLimitedError:
    lowered = {key.lower(): value for key, value in headers.items()}
    retry_after: int | None = None
    raw_retry = lowered.get("retry-after", "").strip()
    if raw_retry.isdigit():
        retry_after = int(raw_retry)

    def rate_header(name: str) -> tuple[str | None, str | None]:
        # Docker Hub was measured sending both spellings with identical values;
        # prefer x-ratelimit-* if a response ever disagrees.
        for spelling in (f"x-{name}", name):
            if spelling in lowered:
                return spelling, lowered[spelling]
        return None, None

    limit_name, limit_value = rate_header("ratelimit-limit")
    remaining_name, remaining_value = rate_header("ratelimit-remaining")
    window: int | None = None
    window_text = ";".join(value for value in (limit_value, remaining_value) if value is not None)
    window_match = re.search(r"w=(\d+)", window_text)
    if window_match:
        window = int(window_match.group(1))
    parts = []
    if limit_name is not None and limit_value is not None:
        parts.append(f"{limit_name} {limit_value}")
    if remaining_name is not None and remaining_value is not None:
        parts.append(f"{remaining_name} {remaining_value}")
    if retry_after is not None:
        parts.append(f"Retry-After {retry_after}s")
    detail = f" ({', '.join(parts)})" if parts else ""
    return RegistryRateLimitedError(
        f"registry rate limit (HTTP 429) for {url}{detail}", retry_after=retry_after, window=window, url=url,
    )


@dataclass(frozen=True)
class Candidate:
    version: str
    released_at: datetime
    age_source: str
    tag: str | None = None
    digest: str | None = None
    # A GitHub Release wheel (KI-250) carries its own identity, because a wheel
    # is not addressed by a registry digest: `asset` is the file name inside the
    # release, `url` its download address, and `sha256` the plain lowercase hex
    # digest this process computed over the bytes it downloaded.
    asset: str | None = None
    url: str | None = None
    sha256: str | None = None


class CandidateTable(dict):
    """Candidate mapping plus the newest stable version the raw listing offered.

    KI-258: an OCI scan filters tags page by page by template and constraint.
    The newest stable template-matching version is captured on the same pass
    (no second listing, no manifest read outside the constraint) so preview and
    resolve can report that a newer upstream line exists outside the declared
    constraint.
    """

    def __init__(self, *args, observed_newest_stable: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.observed_newest_stable = observed_newest_stable


def _iso_datetime(value: object, where: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise RegistryError(f"{where} has no release timestamp")
    raw = value.strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(raw)
        except (TypeError, ValueError, OverflowError) as exc:
            raise RegistryError(f"{where} has an invalid release timestamp {raw!r}") from exc
    if parsed.tzinfo is None:
        raise RegistryError(f"{where} has a timestamp without a timezone")
    return parsed.astimezone(timezone.utc)


def _auth_headers(source: Mapping[str, str]) -> dict[str, str]:
    token_env = source.get("token_env")
    username_env = source.get("username_env")
    password_env = source.get("password_env")
    if token_env:
        token = os.environ.get(token_env, "")
        if not token:
            raise RegistryError(f"required registry token environment variable {token_env} is unset or empty")
        return {"Authorization": f"Bearer {token}"}
    if username_env:
        username = os.environ.get(username_env, "")
        password = os.environ.get(password_env or "", "")
        if not username or not password:
            missing = [name for name, value in ((username_env, username), (password_env or "", password)) if not value]
            raise RegistryError("required registry credential environment variable(s) are unset or empty: " + ", ".join(missing))
        encoded = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        return {"Authorization": f"Basic {encoded}"}
    return {}


class _RegistryRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow secure registry redirects without forwarding credentials cross-origin."""

    @staticmethod
    def _origin(url: str) -> tuple[str, str, int]:
        try:
            parts = urllib.parse.urlsplit(url)
        except ValueError as exc:
            raise RegistryError(f"refusing registry redirect with an invalid URL: {url}") from exc
        if "#" in url:
            raise RegistryError(f"refusing registry URL with a fragment: {url}")
        if parts.scheme.lower() != "https" or not parts.hostname:
            raise RegistryError(f"refusing unsafe non-HTTPS registry redirect to {url}")
        if parts.username is not None or parts.password is not None:
            raise RegistryError(f"refusing registry redirect with embedded credentials: {url}")
        try:
            port = parts.port
        except ValueError as exc:
            raise RegistryError(f"refusing registry redirect with an invalid port: {url}") from exc
        if parts.netloc.endswith(":"):
            raise RegistryError(f"refusing registry redirect with an invalid port: {url}")
        if port is None:
            port = 443
        elif not 1 <= port <= 65535:
            raise RegistryError(f"refusing registry redirect with an invalid port: {url}")
        return parts.scheme.lower(), parts.hostname.lower(), port

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        source_origin = self._origin(req.full_url)
        destination_origin = self._origin(newurl)
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            try:
                _count_registry_request()
            except RegistryRequestBudgetExceeded as exc:
                raise RegistryRequestBudgetExceeded(
                    exc.budget,
                    exc.requests,
                    message=f"registry request budget {exc.budget} reached while following a redirect to {newurl}",
                ) from exc
        if redirected is not None and source_origin != destination_origin:
            for request_headers in (redirected.headers, redirected.unredirected_hdrs):
                for name in tuple(request_headers):
                    if name.casefold() == "authorization":
                        del request_headers[name]
        return redirected


def _urlopen(request: urllib.request.Request, *, timeout: int):
    """Open a registry request with the CMRU redirect credential policy."""
    opener = urllib.request.build_opener(_RegistryRedirectHandler())
    return opener.open(request, timeout=timeout)


def _request(url: str, headers: Mapping[str, str] | None = None) -> tuple[bytes, dict[str, str]]:
    _count_registry_request()
    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    request_headers.update(headers or {})
    request = urllib.request.Request(url, headers=request_headers)
    try:
        with _urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            body = response.read(MAX_METADATA_BYTES + 1)
            if len(body) > MAX_METADATA_BYTES:
                raise RegistryError(f"registry response exceeds {MAX_METADATA_BYTES} bytes: {url}")
            return body, {key.lower(): value for key, value in response.headers.items()}
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            body = exc.read(MAX_METADATA_BYTES + 1) if exc.fp else b""
            excerpt = body[:500].decode("utf-8", errors="replace").replace("\n", " ")
            error = _rate_limited(exc.url or url, exc.headers)
            if excerpt:
                error = RegistryRateLimitedError(
                    f"{error}: {excerpt}", retry_after=error.retry_after, window=error.window, url=error.url,
                )
            raise error from exc
        body = exc.read(MAX_METADATA_BYTES + 1) if exc.fp else b""
        excerpt = body[:500].decode("utf-8", errors="replace").replace("\n", " ")
        detail = f": {excerpt}" if excerpt else ""
        error_type = RegistryNotFoundError if exc.code == 404 else RegistryError
        raise error_type(f"registry returned HTTP {exc.code} for {url}{detail}") from exc
    except urllib.error.URLError as exc:
        raise RegistryError(f"could not reach registry {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RegistryError(f"registry request timed out: {url}") from exc
    except OSError as exc:
        raise RegistryError(f"registry request failed for {url}: {exc}") from exc


def _json(url: str, headers: Mapping[str, str] | None = None) -> tuple[object, dict[str, str]]:
    body, response_headers = _request(url, headers)
    try:
        return json.loads(body), response_headers
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RegistryError(f"registry returned invalid JSON for {url}") from exc


_SEMVER = re.compile(
    r"^v?(?P<major>0|[1-9][0-9]*)(?:\.(?P<minor>0|[1-9][0-9]*))?"
    r"(?:\.(?P<patch>0|[1-9][0-9]*))?(?:-(?P<pre>[0-9A-Za-z.-]+))?"
    r"(?:\+(?P<build>[0-9A-Za-z.-]+))?$"
)


def _semver_key(value: str) -> tuple | None:
    """Return a SemVer-compatible ordering key for common ecosystem versions."""
    match = _SEMVER.fullmatch(value.strip())
    if not match:
        return None
    major = int(match.group("major"))
    minor = int(match.group("minor") or 0)
    patch = int(match.group("patch") or 0)
    prerelease = match.group("pre")
    if prerelease is None:
        pre_key: tuple = ()
        stable = 1
    else:
        stable = 0
        fields = prerelease.split(".")
        pre_key = tuple(
            (0, int(field)) if field.isdigit() else (1, field.lower())
            for field in fields
        )
    return major, minor, patch, stable, pre_key


_COMPARATOR = re.compile(r"^(~=|>=|<=|==|!=|>|<|\^|~)?\s*(.+)$")


def _constraint_parts(constraint: str) -> list[tuple[str, tuple]]:
    """Parse the shared SemVer subset used for cross-registry alignment."""
    if constraint.strip() in {"*", "x", "X"}:
        return []
    parts: list[tuple[str, tuple]] = []
    for text in constraint.split(","):
        match = _COMPARATOR.fullmatch(text.strip())
        if not match:
            raise RegistryError(
                f"unsupported version constraint {constraint!r}; use comma-separated "
                "SemVer comparisons such as '>=1.2.0,<2.0.0'"
            )
        operator = match.group(1) or "=="
        raw_version = match.group(2)
        key = _semver_key(raw_version)
        if key is None:
            raise RegistryError(f"unsupported version constraint {constraint!r}; expected SemVer versions")
        if operator in {"^", "~", "~="}:
            major, minor, patch, _stable, _pre = key
            parts.append((">=", key))
            if operator == "^":
                if major > 0:
                    upper = (major + 1, 0, 0, 1, ())
                elif minor > 0:
                    upper = (0, minor + 1, 0, 1, ())
                else:
                    upper = (0, 0, patch + 1, 1, ())
            elif operator == "~":
                precision = len(raw_version.lstrip("v").split("+", 1)[0].split("-", 1)[0].split("."))
                upper = (major + 1, 0, 0, 1, ()) if precision == 1 else (major, minor + 1, 0, 1, ())
            else:
                # PEP 440 compatible-release syntax: ~=1.4 means <2.0,
                # while ~=1.4.5 means <1.5. This keeps common Python
                # requirements useful without importing a runtime parser.
                precision = len(raw_version.lstrip("v").split("+", 1)[0].split("-", 1)[0].split("."))
                upper = (major + 1, 0, 0, 1, ()) if precision <= 2 else (major, minor + 1, 0, 1, ())
            parts.append(("<", upper))
        else:
            parts.append((operator, key))
    return parts


def validate_constraint(constraint: str) -> None:
    """Raise when a constraint is outside the documented common SemVer subset."""
    if not isinstance(constraint, str) or not constraint.strip():
        raise RegistryError("version constraint must be a non-empty string")
    _constraint_parts(constraint)


def _key_satisfies(key: tuple, parts: list[tuple[str, tuple]]) -> bool:
    for operator, bound in parts:
        if operator == ">=" and not key >= bound:
            return False
        if operator == ">" and not key > bound:
            return False
        if operator == "<=" and not key <= bound:
            return False
        if operator == "<" and not key < bound:
            return False
        if operator == "==" and not key == bound:
            return False
        if operator == "!=" and not key != bound:
            return False
    return True


def version_satisfies(version: str, constraint: str) -> bool:
    key = _semver_key(version)
    if key is None:
        return False
    return _key_satisfies(key, _constraint_parts(constraint))


def constraint_is_line_range(constraint: str) -> bool:
    """Whether the constraint brackets a version line with lower and upper bounds.

    KI-258's nudge applies only to a range such as ``>=8.5.0,<9.0.0-0`` (or an
    expanded caret/tilde range): a bare ``*``, an exact ``==`` or a one-sided
    ``<=`` ceiling has no line shape to move away from.
    """
    parts = _constraint_parts(constraint)
    has_lower = any(operator in {">", ">="} for operator, _bound in parts)
    has_upper = any(operator in {"<", "<="} for operator, _bound in parts)
    return has_lower and has_upper


def version_exceeds_upper_bound(version: str, constraint: str) -> bool:
    """Whether a stable spelling sits above one of the constraint's upper bounds."""
    key = _semver_key(version)
    if key is None or key[3] != 1:
        return False
    for operator, bound in _constraint_parts(constraint):
        if operator == "<" and key >= bound:
            return True
        if operator == "<=" and key > bound:
            return True
    return False


def normalized_version(version: str) -> str:
    """Normalize a SemVer source spelling for cross-source intersection."""
    value = version.strip()
    return value[1:] if value.startswith("v") else value


def pypi_candidates(source: Mapping[str, str], constraint: str = "*") -> dict[str, Candidate]:
    name = source["name"]
    registry = source["registry"].rstrip("/")
    path = urllib.parse.quote(name, safe="")
    if registry.endswith("/simple"):
        url = f"{registry[:-7]}/pypi/{path}/json"
    elif registry.endswith("/pypi"):
        url = f"{registry}/{path}/json"
    else:
        url = f"{registry}/pypi/{path}/json"
    headers = _auth_headers(source)
    token_env = source.get("token_env")
    if token_env:
        token = os.environ.get(token_env, "")
        if not token:
            raise RegistryError(f"required registry token environment variable {token_env} is unset or empty")
        encoded = base64.b64encode(f"__token__:{token}".encode("utf-8")).decode("ascii")
        headers = {"Authorization": f"Basic {encoded}"}
    payload, _headers = _json(url, headers)
    if not isinstance(payload, dict) or not isinstance(payload.get("releases"), dict):
        raise RegistryError(f"PyPI-compatible response for {name!r} has no releases table")
    result: dict[str, Candidate] = {}
    for version, files in payload["releases"].items():
        if (
            not isinstance(version, str) or not version_satisfies(version, constraint)
        ):
            continue
        if not isinstance(files, list) or not files:
            continue
        files = [item for item in files if isinstance(item, dict) and not item.get("yanked")]
        if not files:
            continue
        timestamps = [
            item.get("upload-time") or item.get("upload_time_iso_8601") or item.get("upload_time")
            for item in files
        ]
        valid = [stamp for stamp in timestamps if isinstance(stamp, str) and stamp.strip()]
        if not valid:
            raise RegistryError(f"PyPI release {name}=={version} has no upload timestamp")
        uploaded = max(_iso_datetime(stamp, f"PyPI release {name}=={version}") for stamp in valid)
        key = normalized_version(version)
        result[key] = Candidate(version=version, released_at=uploaded, age_source="pypi-upload-time")
    return result


def npm_candidates(source: Mapping[str, str], constraint: str = "*") -> dict[str, Candidate]:
    name = source["name"]
    registry = source["registry"].rstrip("/")
    url = f"{registry}/{urllib.parse.quote(name, safe='@/')}"
    payload, _headers = _json(url, _auth_headers(source))
    if not isinstance(payload, dict) or not isinstance(payload.get("versions"), dict):
        raise RegistryError(f"npm-compatible response for {name!r} has no versions table")
    times = payload.get("time")
    if not isinstance(times, dict):
        raise RegistryError(f"npm-compatible response for {name!r} has no version timestamps")
    result: dict[str, Candidate] = {}
    for version in payload["versions"]:
        if (
            not isinstance(version, str) or not version_satisfies(version, constraint)
        ):
            continue
        version_record = payload["versions"][version]
        if isinstance(version_record, dict) and version_record.get("deprecated"):
            continue
        stamp = times.get(version)
        if not isinstance(stamp, str) or not stamp.strip():
            raise RegistryError(f"npm release {name}@{version} has no publication timestamp")
        result[normalized_version(version)] = Candidate(
            version=version,
            released_at=_iso_datetime(stamp, f"npm release {name}@{version}"),
            age_source="npm-registry-time",
        )
    return result


def _go_escape(value: str) -> str:
    return "".join("!" + ch.lower() if ch.isupper() else ch for ch in value)


def _go_info(proxy: str, module: str, version: str, source: Mapping[str, str]) -> Candidate:
    escaped_module = "/".join(_go_escape(part) for part in module.split("/"))
    escaped_version = _go_escape(version)
    url = f"{proxy.rstrip('/')}/{escaped_module}/@v/{urllib.parse.quote(escaped_version, safe='!.-+')}.info"
    payload, _headers = _json(url, _auth_headers(source))
    if not isinstance(payload, dict) or payload.get("Version") != version:
        raise RegistryError(f"Go proxy returned invalid version metadata for {module}@{version}")
    return Candidate(
        version=version,
        released_at=_iso_datetime(payload.get("Time"), f"Go module {module}@{version}"),
        age_source="go-proxy-info-vcs-commit-time",
    )


_GO_PSEUDO_VERSION = re.compile(
    r"^v\d+\.\d+\.\d+-(?:[0-9A-Za-z.-]*\.)?\d{14}-[0-9a-f]{12}$"
)


def _go_pseudo_versions_in_constraint(constraint: str) -> set[str]:
    """Return published Go pseudo-versions that can seed a constrained search.

    The proxy's @v/list intentionally omits pseudo-versions. A go.mod-derived
    lower bound is nevertheless an exact, already-known candidate and can be
    checked through its .info endpoint.
    """
    found: set[str] = set()
    for part in constraint.split(","):
        match = _COMPARATOR.fullmatch(part.strip())
        if not match:
            continue
        operator = match.group(1) or "=="
        version = match.group(2).strip()
        if (
            operator in {"==", ">", ">="}
            and _GO_PSEUDO_VERSION.fullmatch(version)
        ):
            found.add(version)
    return found


def _go_latest(proxy: str, module: str, source: Mapping[str, str]) -> Candidate:
    escaped_module = "/".join(_go_escape(part) for part in module.split("/"))
    url = f"{proxy.rstrip('/')}/{escaped_module}/@latest"
    payload, _headers = _json(url, _auth_headers(source))
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("Version"), str)
        or not payload["Version"].startswith("v")
        or _semver_key(payload["Version"]) is None
    ):
        raise RegistryError(f"Go proxy returned invalid latest-version metadata for {module}")
    version = payload["Version"]
    return Candidate(
        version=version,
        released_at=_iso_datetime(payload.get("Time"), f"Go module {module}@{version}"),
        age_source="go-proxy-info-vcs-commit-time",
    )


def go_candidates(source: Mapping[str, str], constraint: str) -> dict[str, Candidate]:
    module = source["module"]
    proxy = source["proxy"].rstrip("/")
    escaped_module = "/".join(_go_escape(part) for part in module.split("/"))
    url = f"{proxy}/{escaped_module}/@v/list"
    body, _headers = _request(url, _auth_headers(source))
    try:
        listed = body.decode("utf-8", errors="strict").splitlines()
    except UnicodeDecodeError as exc:
        raise RegistryError(f"Go proxy returned invalid UTF-8 for {module} version list") from exc
    listed_versions = {
        line.strip() for line in listed if line.strip()
    }
    versions = [v for v in listed_versions if version_satisfies(v, constraint)]
    pseudo_seeds = _go_pseudo_versions_in_constraint(constraint) - listed_versions
    if len(versions) + len(pseudo_seeds) > MAX_REGISTRY_ITEMS:
        raise RegistryError(f"Go proxy listed more than {MAX_REGISTRY_ITEMS} candidates for {module}")
    result: dict[str, Candidate] = {}
    candidates_to_check = [*versions, *sorted(pseudo_seeds)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {
            pool.submit(_go_info, proxy, module, version, source): version
            for version in candidates_to_check
        }
        for future in as_completed(futures):
            version = futures[future]
            try:
                candidate = future.result()
            except RegistryNotFoundError:
                if version in pseudo_seeds:
                    # Constraint bounds are useful seeds only when the proxy
                    # actually publishes that pseudo-version. Other failures
                    # remain hard errors; a listed version missing its .info
                    # is inconsistent proxy metadata.
                    continue
                raise
            if version_satisfies(candidate.version, constraint):
                result[normalized_version(candidate.version)] = candidate

    # The Go proxy protocol excludes pseudo-versions from @v/list. Match the
    # Go command's fallback and consult @latest only when the constraint has no
    # listed candidate. Seeded pseudo-versions still let an existing go.mod
    # baseline participate when the proxy has no @latest endpoint.
    if not versions:
        try:
            latest = _go_latest(proxy, module, source)
        except RegistryNotFoundError:
            if not result:
                raise RegistryError(
                    f"Go proxy returned no listed versions and does not provide @latest for {module}"
                )
        else:
            if version_satisfies(latest.version, constraint):
                key = normalized_version(latest.version)
                existing = result.get(key)
                if existing is None:
                    result[key] = latest
                elif latest.released_at != existing.released_at:
                    raise RegistryError(
                        f"Go proxy returned inconsistent timestamps for {module}@{latest.version}"
                    )
    return result


def _parse_bearer_challenge(value: str) -> dict[str, str] | None:
    match = re.match(r"\s*Bearer\s+(.*)$", value, re.IGNORECASE)
    if not match:
        return None
    fields: dict[str, str] = {}
    for key, val in re.findall(r'([A-Za-z][A-Za-z0-9_-]*)="([^"]*)"', match.group(1)):
        fields[key.lower()] = val
    return fields if fields.get("realm") else None


class _OCIClient:
    def __init__(self, registry: str, repository: str, source: Mapping[str, str]):
        self.registry = registry
        self.repository = repository
        self.source = source
        self.token: str | None = None

    def _authorized_request(self, url: str, headers: Mapping[str, str] | None = None) -> tuple[bytes, dict[str, str]]:
        """One registry request; a 429 with a short Retry-After is retried (bounded)."""
        attempt = 0
        while True:
            try:
                return self._authorized_request_once(url, headers)
            except RegistryRateLimitedError as exc:
                if exc.retry_after is None or exc.retry_after > MAX_RETRY_AFTER_SECONDS or attempt >= MAX_RATE_LIMIT_RETRIES:
                    return self._mirror_manifest_fallback(url, headers, exc)
                attempt += 1
                _sleep(max(exc.retry_after, 1))
            except RegistryError as exc:
                if _is_unreachable_registry_error(exc, url):
                    return self._mirror_manifest_fallback(url, headers, exc)
                raise

    def _mirror_manifest_fallback(
        self,
        url: str,
        headers: Mapping[str, str] | None,
        primary_error: RegistryError,
    ) -> tuple[bytes, dict[str, str]]:
        mirror_url = _docker_hub_manifest_mirror_url(url)
        if (
            mirror_url is None
            or self.source.get("token_env")
            or self.source.get("username_env")
        ):
            raise primary_error
        # the URL check keeps an auth.docker.io failure from being mirrored
        if isinstance(primary_error, RegistryRateLimitedError):
            if primary_error.url != url:
                raise primary_error

        parsed = urllib.parse.urlsplit(url)
        reason = "rate-limited" if isinstance(primary_error, RegistryRateLimitedError) else "unreachable"
        # The mirror is an anonymous Docker Hub cache, not a generic OCI mirror:
        # ghcr.io and mcr.microsoft.com requests never enter this path.
        mirror_headers = {
            name: value for name, value in (headers or {}).items()
            if name.casefold() != "authorization"
        }
        try:
            response = _request(mirror_url, mirror_headers)
        except RegistryRequestBudgetExceeded:
            raise
        except RegistryError as mirror_error:
            # Keep the mirror's host and response detail in this message. The
            # original Hub failure remains the cause; a mirror quota is not a
            # Docker Hub hourly-limit answer.
            raise RegistryError(
                f"mirror.gcr.io failed for Docker Hub manifest {parsed.path}: {mirror_error}"
            ) from primary_error

        manifest_body, manifest_headers = response
        mirror_digest = manifest_headers.get("docker-content-digest", "")
        if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", mirror_digest):
            raise RegistryError(
                "mirror.gcr.io returned a manifest without a valid sha256 "
                "docker-content-digest header"
            )
        measured_digest = f"sha256:{hashlib.sha256(manifest_body).hexdigest()}"
        if mirror_digest.casefold() != measured_digest:
            raise RegistryError(
                "mirror.gcr.io returned a manifest whose body does not match "
                f"its docker-content-digest header ({mirror_digest})"
            )

        _warn_manifest_mirror_fallback(self.registry, self.repository, reason, primary_error)
        return response

    def _authorized_request_once(self, url: str, headers: Mapping[str, str] | None = None) -> tuple[bytes, dict[str, str]]:
        _count_registry_request()
        request_headers = {"User-Agent": USER_AGENT, **dict(headers or {})}
        if self.token:
            request_headers["Authorization"] = f"Bearer {self.token}"
        elif self.source.get("token_env"):
            request_headers.update(_auth_headers(self.source))
        request = urllib.request.Request(url, headers=request_headers)
        try:
            with _urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                body = response.read(MAX_METADATA_BYTES + 1)
                if len(body) > MAX_METADATA_BYTES:
                    raise RegistryError(f"registry response exceeds {MAX_METADATA_BYTES} bytes: {url}")
                return body, {key.lower(): value for key, value in response.headers.items()}
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise _rate_limited(exc.url or url, exc.headers) from exc
            challenge = _parse_bearer_challenge(exc.headers.get("WWW-Authenticate", ""))
            if exc.code != 401 or challenge is None or self.source.get("token_env"):
                body = exc.read(MAX_METADATA_BYTES + 1) if exc.fp else b""
                excerpt = body[:500].decode("utf-8", errors="replace").replace("\n", " ")
                detail = f": {excerpt}" if excerpt else ""
                error_type = RegistryNotFoundError if exc.code == 404 else RegistryError
                raise error_type(f"OCI registry returned HTTP {exc.code} for {url}{detail}") from exc
        except urllib.error.URLError as exc:
            raise RegistryError(f"could not reach OCI registry {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RegistryError(f"OCI registry request timed out: {url}") from exc
        except OSError as exc:
            raise RegistryError(f"OCI registry request failed for {url}: {exc}") from exc
        realm_url = challenge["realm"]
        try:
            _RegistryRedirectHandler._origin(realm_url)
        except RegistryError as exc:
            raise RegistryError(f"OCI registry provided an unsafe bearer-token realm for {url}") from exc
        realm = urllib.parse.urlsplit(realm_url)
        if self.source.get("username_env"):
            registry_origin = _RegistryRedirectHandler._origin(self.registry)
            allowed_external_realms = (
                {("https", "auth.docker.io", 443)}
                if registry_origin == ("https", "registry-1.docker.io", 443) else set()
            )
            realm_origin = _RegistryRedirectHandler._origin(realm_url)
            if realm_origin != registry_origin and realm_origin not in allowed_external_realms:
                raise RegistryError(
                    f"OCI registry credential realm {realm.netloc!r} is outside the configured registry"
                )
        params = {key: value for key, value in challenge.items() if key in {"service", "scope"}}
        token_url = challenge["realm"] + ("&" if "?" in challenge["realm"] else "?") + urllib.parse.urlencode(params)
        token_headers: dict[str, str] = {}
        if self.source.get("username_env"):
            token_headers = _auth_headers(self.source)
        token_payload, _ = _json(token_url, token_headers)
        if not isinstance(token_payload, dict):
            raise RegistryError(f"OCI registry returned an invalid bearer token response for {url}")
        token = token_payload.get("token") or token_payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise RegistryError(f"OCI registry bearer response omitted a token for {url}")
        self.token = token
        return _request(url, {**request_headers, "Authorization": f"Bearer {token}"})

    def _json(self, url: str, headers: Mapping[str, str] | None = None) -> tuple[dict, dict[str, str]]:
        body, response_headers = self._authorized_request(url, headers)
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RegistryError(f"OCI registry returned invalid JSON for {url}") from exc
        if not isinstance(payload, dict):
            raise RegistryError(f"OCI registry returned a non-object response for {url}")
        return payload, response_headers

    def iter_pages(self) -> Iterator[list[str]]:
        """Yield each raw ``tags/list`` page in registry order (KI-123).

        The paging safety contract is exactly the unfiltered listing's: a page
        limit, the ``last=``/origin/path comparison on the ``Link`` header, the
        redirect-origin refusal, and an error when the registry lists nothing.
        Callers that count a ceiling do it on their own filtered set, so the raw
        length is never accumulated here: ``docker.io/library/node`` lists 9357
        tags and no caller needs all of them.

        Do not mirror this listing. On 2026-12-05, the same
        ``library/node`` ``{version}-slim`` / ``>=26,<27`` selection matched 128
        Docker Hub tags but only 55 mirror tags; other measured repositories were
        also incomplete. A mirror listing could silently choose an older version.
        The fallback is intentionally limited to manifest reads.
        """
        url = f"{self.registry}/v2/{self.repository}/tags/list?n=1000"
        expected = urllib.parse.urlsplit(url)
        expected_origin = _RegistryRedirectHandler._origin(url)
        page_count = 0
        listed_any = False
        while url:
            page_count += 1
            if page_count > 100:
                raise RegistryError(f"OCI tag listing exceeded 100 pages for {self.repository}")
            payload, headers = self._json(url, {"Accept": "application/json"})
            page = payload.get("tags")
            if not isinstance(page, list) or not all(isinstance(t, str) for t in page):
                raise RegistryError(f"OCI registry returned an invalid tag list for {self.repository}")
            if page:
                listed_any = True
            link = headers.get("link", "")
            next_match = re.search(r"<([^>]+)>\s*;\s*rel=\"?next\"?", link, re.IGNORECASE)
            if next_match:
                next_url = urllib.parse.urljoin(url, next_match.group(1))
                parsed = urllib.parse.urlsplit(next_url)
                try:
                    next_origin = _RegistryRedirectHandler._origin(next_url)
                except RegistryError as exc:
                    raise RegistryError(
                        f"OCI registry returned an unsafe pagination link for {self.repository}"
                    ) from exc
                # _origin rejects any literal fragment marker, including an empty
                # fragment. Keep this comparison focused on origin and endpoint path.
                if next_origin != expected_origin or parsed.path != expected.path:
                    raise RegistryError(
                        f"OCI registry returned an unsafe pagination link for {self.repository}"
                    )
                following = next_url
            else:
                following = ""
            yield page
            url = following
        if not listed_any:
            raise RegistryError(f"OCI registry returned no tags for {self.repository}")

    def tag_list(self) -> list[str]:
        """Every raw tag. Prefer :meth:`iter_pages` for a template-filtered scan."""
        tags: list[str] = []
        for page in self.iter_pages():
            tags.extend(page)
            if len(tags) > MAX_REGISTRY_ITEMS:
                raise RegistryError(f"OCI registry listed more than {MAX_REGISTRY_ITEMS} tags for {self.repository}")
        return tags

    def tag_evidence(self, tag: str) -> tuple[datetime, str, str]:
        accept = ", ".join((
            "application/vnd.oci.image.index.v1+json",
            "application/vnd.docker.distribution.manifest.list.v2+json",
            "application/vnd.oci.image.manifest.v1+json",
            "application/vnd.docker.distribution.manifest.v2+json",
        ))
        url = f"{self.registry}/v2/{self.repository}/manifests/{urllib.parse.quote(tag, safe='._+-') }"
        manifest, headers = self._json(url, {"Accept": accept})
        digest = headers.get("docker-content-digest", "")
        last_modified = headers.get("last-modified")
        if last_modified:
            return _iso_datetime(last_modified, f"OCI registry tag {tag}"), "oci-registry-last-modified", digest
        manifests = manifest.get("manifests")
        if manifests is not None and not isinstance(manifests, list):
            raise RegistryError(f"OCI image index for {tag} has an invalid platform manifest list")
        if manifests:
            if len(manifests) > 128:
                raise RegistryError(f"OCI image index for {tag} has more than 128 platform manifests")
            for descriptor in manifests:
                if not isinstance(descriptor, dict) or not isinstance(descriptor.get("digest"), str):
                    raise RegistryError(f"OCI image index for {tag} has an invalid platform descriptor")
            image_manifests = [
                descriptor for descriptor in manifests
                if not _is_docker_attestation_descriptor(descriptor)
            ]
            if not image_manifests:
                raise RegistryError(f"OCI image index for {tag} has no runnable image manifests")
            dates: list[datetime] = []
            age_sources: list[str] = []
            for descriptor in image_manifests:
                child_url = f"{self.registry}/v2/{self.repository}/manifests/{urllib.parse.quote(descriptor['digest'], safe=':._+-')}"
                child, child_headers = self._json(child_url, {"Accept": accept})
                child_last_modified = child_headers.get("last-modified")
                if child_last_modified:
                    dates.append(_iso_datetime(child_last_modified, f"OCI registry manifest {descriptor['digest']}"))
                    age_sources.append("oci-registry-last-modified")
                    continue
                child_created = self._created_time(child)
                if child_created:
                    dates.append(child_created)
                    age_sources.append("oci-image-created-fallback")
                    continue
                child_config = child.get("config")
                if isinstance(child_config, dict) and isinstance(child_config.get("digest"), str):
                    blob_url = f"{self.registry}/v2/{self.repository}/blobs/{urllib.parse.quote(child_config['digest'], safe=':._+-')}"
                    child_body, _ = self._authorized_request(blob_url, {"Accept": "application/json"})
                    try:
                        child_config_doc = json.loads(child_body)
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise RegistryError(f"OCI image config for {tag} is invalid JSON") from exc
                    if isinstance(child_config_doc, dict):
                        child_date = child_config_doc.get("created")
                        if isinstance(child_date, str) and child_date.strip():
                            dates.append(_iso_datetime(child_date, f"OCI image {tag}"))
                            age_sources.append("oci-image-created-fallback")
            if dates:
                if len(dates) != len(image_manifests):
                    index_created = self._created_time(manifest)
                    if index_created:
                        return max([index_created, *dates]), "oci-image-created-fallback", digest
                    raise RegistryError(
                        f"OCI image index for {tag} has platform manifests without a usable timestamp"
                    )
                # The tag can point at several platform manifests; use the
                # newest platform date so every selected platform satisfies
                # the declared age window.
                return max(dates), (
                    "oci-image-created-fallback"
                    if "oci-image-created-fallback" in age_sources
                    else "oci-registry-last-modified"
                ), digest
        created = self._created_time(manifest)
        if created:
            return created, "oci-image-created-fallback", digest
        config = manifest.get("config")
        if isinstance(config, dict) and isinstance(config.get("digest"), str):
            blob_url = f"{self.registry}/v2/{self.repository}/blobs/{urllib.parse.quote(config['digest'], safe=':._+-')}"
            config_body, _ = self._authorized_request(blob_url, {"Accept": "application/json"})
            try:
                config_doc = json.loads(config_body)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RegistryError(f"OCI image config for {tag} is invalid JSON") from exc
            if isinstance(config_doc, dict):
                value = config_doc.get("created")
                if isinstance(value, str) and value.strip():
                    return _iso_datetime(value, f"OCI image {tag}"), "oci-image-created-fallback", digest
        raise RegistryError(
            f"OCI tag {tag!r} has neither a registry Last-Modified timestamp nor an "
            "org.opencontainers.image.created/config created timestamp"
        )

    def tag_timestamp(self, tag: str) -> tuple[datetime, str]:
        """Read age metadata for a SemVer tag without requiring digest state."""
        stamp, age_source, _digest = self.tag_evidence(tag)
        return stamp, age_source

    @staticmethod
    def _created_time(manifest: Mapping[str, object]) -> datetime | None:
        annotations = manifest.get("annotations")
        if not isinstance(annotations, dict):
            return None
        value = annotations.get("org.opencontainers.image.created")
        if isinstance(value, str) and value.strip():
            return _iso_datetime(value, "OCI image annotation")
        return None


def _is_docker_attestation_descriptor(descriptor: Mapping[str, object]) -> bool:
    """Attestations share OCI indexes with runnable images but are not runtime variants."""
    annotations = descriptor.get("annotations")
    return (
        isinstance(annotations, dict)
        and annotations.get("vnd.docker.reference.type") == "attestation-manifest"
    )


def _docker_hub_manifest_mirror_url(url: str) -> str | None:
    """Map only Docker Hub manifest URLs to the byte-identical public GCR cache."""
    try:
        parts = urllib.parse.urlsplit(url)
        if (
            parts.scheme.lower() != "https"
            or parts.hostname is None
            or parts.hostname.lower() != "registry-1.docker.io"
            or parts.port is not None
            or parts.netloc.endswith(":")
            or "/manifests/" not in parts.path
        ):
            return None
    except ValueError:
        return None
    # ``mirror.gcr.io`` serves Docker Hub repositories at /v2/<bare-repo>/...;
    # it is not /v2/docker.io/<repo>, and it does not serve ghcr.io or MCR.
    return urllib.parse.urlunsplit(("https", "mirror.gcr.io", parts.path, parts.query, ""))


def _is_unreachable_registry_error(error: RegistryError, url: str) -> bool:
    cause = error.__cause__
    return (
        isinstance(cause, (urllib.error.URLError, TimeoutError, OSError))
        and url in str(error)
    )


def _warn_manifest_mirror_fallback(
    registry: str, repository: str, reason: str, primary_error: RegistryError,
) -> None:
    key = (registry, reason)
    if key in _MANIFEST_FALLBACK_WARNINGS:
        return
    _MANIFEST_FALLBACK_WARNINGS.add(key)
    window = (
        f" (quota window {primary_error.window} seconds)"
        if isinstance(primary_error, RegistryRateLimitedError) and primary_error.window is not None
        else ""
    )
    print(
        f"CMRU versions: warning: {registry} manifest read for {repository} was {reason}{window}; "
        "mirror.gcr.io answered instead",
        file=sys.stderr,
    )


def _oci_identity(image: str) -> tuple[str, str]:
    registry, separator, repository = image.partition("/")
    if not separator:
        raise RegistryError("OCI image must include registry host and repository")
    if not repository:
        raise RegistryError("OCI image must include registry host and repository")
    if registry in {"docker.io", "index.docker.io"}:
        registry = "registry-1.docker.io"
    return f"https://{registry}", repository


def _merge_oci_candidate(result: dict[str, Candidate], candidate: Candidate) -> None:
    key = normalized_version(candidate.version)
    previous = result.get(key)
    if previous is None:
        result[key] = candidate
    else:
        result[key] = max(
            (previous, candidate),
            key=lambda item: (
                item.released_at,
                item.tag if item.tag is not None else "",
                item.age_source,
            ),
        )


def _oci_tag_matcher(template: str, constraint: str) -> tuple[re.Pattern[str], Callable[[str], str | None]]:
    """A page-time matcher: one raw tag -> its version when it matches, else ``None``.

    KI-123: the template filter and the constraint are applied to each page as
    it arrives, so a repository that lists 9357 raw tags never has to be held in
    memory to decide a template that matches a few dozen.
    """
    pattern = re.escape(template)
    pattern = pattern.replace(re.escape("{version}"), r"(?P<version>.+?)")
    tag_re = re.compile("^" + pattern + "$")

    def match(raw: str) -> str | None:
        found = tag_re.fullmatch(raw)
        if not found:
            return None
        version = found.group("version")
        return version if version_satisfies(version, constraint) else None

    return tag_re, match


def oci_matching_tag_count(source: Mapping[str, str], constraint: str) -> int:
    """How many tags this image lists that match the target's template and constraint.

    This is the number the OCI tag ceiling is defined on (:data:`MAX_OCI_TAG_MATCHES`),
    and the number a caller must compare against it before it recommends
    ``selection = "semver"`` to an operator (KI-230). It pages the registry, so it
    costs requests but fetches no manifests, and it holds only a counter: the raw
    listing is never accumulated here either.
    """
    registry, repository = _oci_identity(source["image"])
    client = _OCIClient(registry, repository, source)
    _pattern, match = _oci_tag_matcher(source["tag"], constraint)
    count = 0
    for page in client.iter_pages():
        for raw in page:
            if match(raw) is not None:
                count += 1
    return count


def _collect_oci_matches(
    client: _OCIClient, source: Mapping[str, str], constraint: str,
) -> tuple[list[tuple[str, str]], str | None]:
    """Matched ``(tag, version)`` pairs plus the newest stable template match.

    Both come from one page pass: the constraint is checked separately so the
    KI-258 nudge can see a newer stable line the constraint excludes without a
    second listing or any manifest read for it.
    """
    _pattern, match = _oci_tag_matcher(source["tag"], "*")
    parts = _constraint_parts(constraint)
    matched: list[tuple[str, str]] = []
    newest_stable: str | None = None
    newest_stable_key: tuple | None = None
    for page in client.iter_pages():
        for raw in page:
            version = match(raw)
            if version is None:
                continue
            key = _semver_key(version)
            if key is not None and key[3] == 1 and (
                newest_stable_key is None or key > newest_stable_key
            ):
                newest_stable_key = key
                newest_stable = version
            if key is None or not _key_satisfies(key, parts):
                continue
            matched.append((raw, version))
            if len(matched) > MAX_OCI_TAG_MATCHES:
                raise RegistryError(
                    f"OCI image {source['image']} has more than {MAX_OCI_TAG_MATCHES} tags matching "
                    f"its template {source['tag']!r} and constraint {constraint!r}; "
                    "narrow the constraint or bracket the version range"
                )
    if not matched:
        raise RegistryError(f"OCI image {source['image']} has no tags matching its template and constraint")
    return matched, newest_stable


def oci_candidates(
    source: Mapping[str, str], constraint: str, cutoff: datetime | None = None,
) -> dict[str, Candidate]:
    """Candidate tags with age evidence.

    Without ``cutoff`` every matching tag is examined (needed when several
    sources must agree on a version). With ``cutoff`` the matching tags are
    sorted newest-first by version and examined one version at a time, stopping
    at the first that is old enough: the caller wants the newest eligible
    version, so older tags are never fetched (each costs a pull-metered
    manifest GET plus one per platform on Docker Hub).
    """
    registry, repository = _oci_identity(source["image"])
    client = _OCIClient(registry, repository, source)
    matched, newest_stable = _collect_oci_matches(client, source, constraint)
    result: dict[str, Candidate] = CandidateTable(observed_newest_stable=newest_stable)
    if cutoff is not None:
        ordered = sorted(matched, key=lambda item: _semver_key(item[1]), reverse=True)
        for _key, group in groupby(ordered, key=lambda item: _semver_key(item[1])):
            keys: set[str] = set()
            for tag, version in group:
                stamp, age_source, digest = client.tag_evidence(tag)
                _merge_oci_candidate(result, Candidate(
                    version=version, released_at=stamp, age_source=age_source, tag=tag,
                    digest=digest or None,
                ))
                keys.add(normalized_version(version))
            # Stop only when the MERGED candidate (newest stamp per normalised
            # key) is eligible; one old spelling of a version whose other
            # spelling is too new must fall back to an older version.
            if any(result[key].released_at <= cutoff for key in keys):
                break
        return result
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(client.tag_evidence, tag): (tag, version) for tag, version in matched}
        for future in as_completed(futures):
            tag, version = futures[future]
            stamp, age_source, digest = future.result()
            _merge_oci_candidate(result, Candidate(
                version=version, released_at=stamp, age_source=age_source, tag=tag,
                digest=digest or None,
            ))
    return result


def oci_rolling_candidate(source: Mapping[str, str]) -> Candidate:
    """Resolve one literal OCI tag with timestamp and immutable digest evidence."""
    registry, repository = _oci_identity(source["image"])
    client = _OCIClient(registry, repository, source)
    tag = source["tag"]
    stamp, age_source, digest = client.tag_evidence(tag)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise RegistryError(
            f"OCI registry tag {tag!r} has no valid Docker-Content-Digest sha256 evidence"
        )
    return Candidate(version=tag, released_at=stamp, age_source=age_source, tag=tag, digest=digest)


# --- GitHub Release wheels ------------------------------------------------
# A wheel this estate builds is published to a versioned GitHub Release, never to
# an index (cli-extended is unclaimed on PyPI: a dependency-confusion hole, CX-D2).
# The release IS the registry: its tag names the version, its wheel asset names
# the file, and the ``.sha256`` sidecar uploaded beside the wheel states the
# digest. The release's ``latest.json`` pointer is deliberately NOT a source: a
# pointer served over the same channel as the bytes it names can only vouch for
# itself, which is exactly what the tester-unified Dockerfile rejects.
GITHUB_RELEASES_URL = "https://api.github.com/repos/{repository}/releases"
GITHUB_RELEASES_PER_PAGE = 100
# GitHub pages a release listing, so a bounded number of pages is read; a listing
# still full at the cap is REFUSED rather than silently truncated, because a
# truncated listing would report an older release as the newest compatible one.
MAX_RELEASE_PAGES = 20
#: A release wheel's digest lives in a sidecar asset named ``<wheel>.sha256``.
GITHUB_SIDECAR_SUFFIX = ".sha256"
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def _github_headers(source: Mapping[str, str]) -> dict[str, str]:
    """GitHub API and asset headers, with the source's token when one is declared."""
    return {"Accept": "application/vnd.github+json", **_auth_headers(source)}


def _github_releases(repository: str, source: Mapping[str, str]) -> Iterator[dict]:
    """Every release of a public/authorized repository, newest-created first."""
    quoted = urllib.parse.quote(repository, safe="/")
    headers = _github_headers(source)
    read = 0
    for page in range(1, MAX_RELEASE_PAGES + 1):
        url = (
            f"{GITHUB_RELEASES_URL.format(repository=quoted)}"
            f"?per_page={GITHUB_RELEASES_PER_PAGE}&page={page}"
        )
        payload, _headers = _json(url, headers)
        if not isinstance(payload, list):
            raise RegistryError(f"GitHub releases listing for {repository} is not a JSON array")
        for entry in payload:
            if isinstance(entry, dict):
                yield entry
        read += len(payload)
        if len(payload) < GITHUB_RELEASES_PER_PAGE:
            return
    raise RegistryError(
        f"GitHub repository {repository} still returns releases after {read}: narrow the source's "
        "release_tag, or raise MAX_RELEASE_PAGES, so a truncated listing cannot pass for a complete one"
    )


def _github_asset(release: Mapping[str, object], name: str, where: str) -> dict:
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise RegistryError(f"{where} has no asset list")
    for asset in assets:
        if isinstance(asset, dict) and asset.get("name") == name:
            return asset
    raise RegistryError(f"{where} publishes no asset named {name!r}")


def _github_asset_url(asset: Mapping[str, object], repository: str, where: str) -> str:
    """The release download URL, checked to be this repository's own release asset."""
    url = asset.get("browser_download_url")
    if not isinstance(url, str):
        raise RegistryError(f"{where} asset has no download URL")
    prefix = f"https://github.com/{repository}/releases/download/"
    if not url.startswith(prefix):
        raise RegistryError(f"{where} asset URL {url!r} is not under {prefix}")
    return url


def _github_sidecar_digest(payload: bytes, asset_name: str, where: str) -> str:
    """The wheel digest stated by its sidecar, in sha256sum's ``<hex>  <name>`` form."""
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RegistryError(f"{where}: the {asset_name}{GITHUB_SIDECAR_SUFFIX} asset is not text") from exc
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise RegistryError(f"{where}: the {asset_name}{GITHUB_SIDECAR_SUFFIX} asset is empty")
    fields = lines[0].split()
    digest = fields[0].lower()
    if not _SHA256_HEX.fullmatch(digest):
        raise RegistryError(
            f"{where}: the {asset_name}{GITHUB_SIDECAR_SUFFIX} asset states {fields[0]!r}, "
            "not a sha256 digest (64 lowercase hex digits)"
        )
    if len(fields) > 1 and fields[1].removeprefix("*") != asset_name:
        raise RegistryError(
            f"{where}: the sidecar names {fields[1]!r}, but the release publishes {asset_name!r}"
        )
    return digest


def _github_verified_wheel(
    release: Mapping[str, object], version: str, source: Mapping[str, str], where: str,
) -> tuple[str, str, str]:
    """``(asset name, url, sha256)``: the release's wheel, hashed and matched to its sidecar.

    The recorded digest is the digest of bytes this process downloaded, so a
    sidecar that merely names another file is refused instead of being trusted
    on the strength of the channel that served it.
    """
    name = str(source["asset"]).replace("{version}", version)
    asset = _github_asset(release, name, where)
    if asset.get("state") not in (None, "uploaded"):
        raise RegistryError(f"{where} asset {name!r} is not uploaded ({asset.get('state')!r})")
    url = _github_asset_url(asset, str(source["repository"]), where)
    sidecar = _github_asset(release, name + GITHUB_SIDECAR_SUFFIX, where)
    sidecar_url = _github_asset_url(sidecar, str(source["repository"]), where)
    declared = _github_sidecar_digest(
        _request(sidecar_url, _github_headers(source))[0], name, where,
    )
    payload, _headers = _request(url, _github_headers(source))
    computed = hashlib.sha256(payload).hexdigest()
    stated_size = asset.get("size")
    if isinstance(stated_size, int) and not isinstance(stated_size, bool) and stated_size != len(payload):
        raise RegistryError(
            f"{where} asset {name!r} declares {stated_size} bytes but returned {len(payload)}"
        )
    if computed != declared:
        raise RegistryError(
            f"{where} asset {name!r} does not match its own sidecar: "
            f"sidecar {declared}, downloaded bytes {computed}"
        )
    # GitHub publishes its own asset ``digest`` for newer uploads. Two statements
    # about the same bytes must agree; a disagreement is a refusal, never a choice
    # of whichever field is convenient.
    recorded = asset.get("digest")
    if isinstance(recorded, str) and recorded.removeprefix("sha256:") != declared:
        raise RegistryError(
            f"{where} asset {name!r} is described as {recorded}, but its sidecar and bytes "
            f"agree on sha256:{declared}"
        )
    return name, url, declared


def github_release_candidates(
    source: Mapping[str, str], constraint: str, cutoff: datetime | None = None,
) -> dict[str, Candidate]:
    """Wheel candidates from a repository's versioned GitHub Releases.

    A release's ``published_at`` is its age evidence. Drafts carry none, so they
    are skipped; a published release is judged by the same window arithmetic as
    every other source. ``cutoff`` stops the asset verification after the newest
    eligible version, so one resolve downloads one wheel.
    """
    repository = source["repository"]
    # The same page-time ``{version}`` template filter the OCI source uses.
    _pattern, match = _oci_tag_matcher(str(source["release_tag"]), constraint)
    matched: list[tuple[str, dict]] = []
    for release in _github_releases(repository, source):
        if release.get("draft") is True:
            continue
        tag = release.get("tag_name")
        version = match(tag) if isinstance(tag, str) else None
        if version is not None:
            matched.append((version, release))
    if not matched:
        raise RegistryError(
            f"GitHub repository {repository} has no release whose tag matches "
            f"{source['release_tag']!r} and constraint {constraint!r}"
        )
    ordered = sorted(matched, key=lambda item: _semver_key(item[0]), reverse=True)
    result: dict[str, Candidate] = {}
    for _key, group in groupby(ordered, key=lambda item: _semver_key(item[0])):
        keys: set[str] = set()
        for version, release in group:
            tag = str(release["tag_name"])
            where = f"GitHub release {repository}@{tag}"
            stamp = _iso_datetime(release.get("published_at"), where)
            asset, url, digest = _github_verified_wheel(release, version, source, where)
            candidate = Candidate(
                version=version, released_at=stamp, age_source="github-release-published-at",
                tag=tag, asset=asset, url=url, sha256=digest,
            )
            key = normalized_version(version)
            previous = result.get(key)
            if previous is None or candidate.released_at > previous.released_at:
                result[key] = candidate
            keys.add(key)
        # Same stop rule as the OCI scan: the caller wants the newest eligible
        # version, so a newer group that is entirely too young must fall through.
        if cutoff is not None and any(result[key].released_at <= cutoff for key in keys):
            break
    return result


def candidates(
    source_type: str, source: Mapping[str, str], constraint: str, cutoff: datetime | None = None,
) -> dict[str, Candidate]:
    """``cutoff`` lets an OCI or release scan stop at the newest age-eligible version;
    the other sources ignore it."""
    if source_type == "pypi":
        return pypi_candidates(source, constraint)
    if source_type == "npm":
        return npm_candidates(source, constraint)
    if source_type == "go":
        return go_candidates(source, constraint)
    if source_type == "oci":
        return oci_candidates(source, constraint, cutoff)
    if source_type == "github-release":
        return github_release_candidates(source, constraint, cutoff)
    raise RegistryError(f"unsupported version source type {source_type!r}")


def candidate_for(source_type: str, source: Mapping[str, str], version: str) -> Candidate:
    """Read metadata for one exact version, preserving normal HTTP failure semantics."""
    all_candidates = candidates(source_type, source, f"=={version}")
    candidate = all_candidates.get(normalized_version(version))
    if candidate is None:
        raise RegistryError(f"registry does not publish exact version {version!r}")
    return candidate
