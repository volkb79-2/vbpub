"""Registry request economy for ``cmru versions`` (KI-121): newest-first OCI scan, 429 handling, resume."""
from __future__ import annotations

import json
import hashlib
import io
import types
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path

import pytest
from cli_extended import CliFailure

from cmru import version_registry as registry
from cmru import versions

NOW = datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc)
OLD = NOW - timedelta(days=30)
FRESH = NOW - timedelta(days=2)


_oci_client = registry._OCIClient


def _pages_hook(_monkeypatch):
    """The listing seam: ``_OCIClient.iter_pages`` (KI-123 page-time filtering)."""
    return _oci_client


def _http_error(
    code: int, *, url: str = "https://registry.example/x", body: bytes = b"", **headers: str,
) -> urllib.error.HTTPError:
    message = Message()
    for key, value in headers.items():
        message[key.replace("_", "-")] = value
    return urllib.error.HTTPError(url, code, "err", message, io.BytesIO(body) if body else None)


class _Response:
    def __init__(self, body: bytes, headers: dict[str, str] | None = None):
        self.body = body
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, _limit: int = -1):
        return self.body


class _RedirectThenSuccessOpener:
    def __init__(self, redirect_handler, calls: list[str]):
        self.redirect_handler = redirect_handler
        self.calls = calls

    def open(self, request, *, timeout):
        self.calls.append(request.full_url)
        if len(self.calls) == 1:
            redirected = self.redirect_handler.redirect_request(
                request, None, 302, "Found", {}, "https://registry.example/final",
            )
            assert redirected is not None
            return self.open(redirected, timeout=timeout)
        return _Response(b"ok")


@pytest.fixture(autouse=True)
def _reset_registry_request_state():
    registry.reset_request_state()
    yield
    registry.reset_request_state()


# --- 429 classification and bounded retry ---------------------------------------------------

def test_rate_limited_error_reads_hub_and_retry_after_headers():
    hub = registry._rate_limited("https://hub/x", {"RateLimit-Limit": "100;w=3600", "ratelimit-remaining": "0;w=3600"})
    assert isinstance(hub, registry.RegistryRateLimitedError)
    assert hub.retry_after is None and hub.window == 3600
    assert "ratelimit-limit 100;w=3600" in str(hub) and "ratelimit-remaining 0;w=3600" in str(hub)
    retry = registry._rate_limited("https://hub/x", {"Retry-After": " 7 "})
    assert retry.retry_after == 7 and retry.window is None and "Retry-After 7s" in str(retry)
    bare = registry._rate_limited("https://hub/x", {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
    assert bare.retry_after is None and str(bare).endswith("https://hub/x")


def test_rate_limited_error_reads_x_header_only():
    error = registry._rate_limited(
        "https://hub/x", {"x-ratelimit-remaining": "0;w=3600"},
    )

    assert error.window == 3600
    assert "x-ratelimit-remaining 0;w=3600" in str(error)


def test_rate_limited_error_prefers_x_spelling_when_both_exist():
    error = registry._rate_limited("https://hub/x", {
        "ratelimit-limit": "100;w=60",
        "x-ratelimit-limit": "100;w=3600",
        "ratelimit-remaining": "0;w=60",
        "x-ratelimit-remaining": "0;w=3600",
    })

    message = str(error)
    assert error.window == 3600
    assert "x-ratelimit-limit 100;w=3600" in message
    assert "x-ratelimit-remaining 0;w=3600" in message
    assert "100;w=60" not in message and "0;w=60" not in message
    assert message.count("ratelimit-limit") == 1
    assert message.count("ratelimit-remaining") == 1


def test_plain_request_maps_429_to_rate_limited(monkeypatch):
    response_url = "https://redirect.example/v2/x"
    monkeypatch.setattr(
        registry, "_urlopen",
        lambda *_a, **_k: (_ for _ in ()).throw(_http_error(429, url=response_url, Retry_After="5")),
    )
    with pytest.raises(registry.RegistryRateLimitedError) as info:
        registry._request("https://registry.example/x")
    assert info.value.retry_after == 5 and info.value.url == response_url


def _client(registry_url: str = "https://registry.example", source: dict[str, str] | None = None):
    return registry._OCIClient(registry_url, "acme/app", source or {})


def _manifest_response() -> _Response:
    body = b'{"annotations":{"org.opencontainers.image.created":"2026-01-02T03:04:05Z"}}'
    return _Response(
        body,
        {"docker-content-digest": "sha256:" + hashlib.sha256(body).hexdigest()},
    )


def test_docker_hub_manifest_mirror_url_returns_none_for_malformed_ipv6_url():
    assert registry._docker_hub_manifest_mirror_url(
        "https://[::1/v2/x/manifests/y",
    ) is None


def test_docker_hub_manifest_mirror_url_refuses_explicit_port():
    canonical = "https://registry-1.docker.io/v2/library/alpine/manifests/latest"
    assert registry._docker_hub_manifest_mirror_url(canonical) == (
        "https://mirror.gcr.io/v2/library/alpine/manifests/latest"
    )
    assert registry._docker_hub_manifest_mirror_url(
        "https://registry-1.docker.io:443/v2/library/alpine/manifests/latest",
    ) is None
    # urlsplit().port is None for an explicit empty port; reject its trailing colon too.
    assert registry._docker_hub_manifest_mirror_url(
        "https://registry-1.docker.io:/v2/library/alpine/manifests/latest",
    ) is None


def test_docker_hub_manifest_429_falls_back_to_mirror_with_one_warning(monkeypatch, capsys):
    calls: list[urllib.request.Request] = []

    def open_request(request, *, timeout):
        calls.append(request)
        if "registry-1.docker.io" in request.full_url:
            raise _http_error(
                429, url=request.full_url,
                ratelimit_limit="100;w=3600", ratelimit_remaining="0;w=3600",
            )
        assert "mirror.gcr.io" in request.full_url
        # A Hub bearer token is never forwarded to the anonymous public mirror.
        assert not any(name.casefold() == "authorization" for name in request.headers)
        return _manifest_response()

    monkeypatch.setattr(registry, "_urlopen", open_request)
    client = registry._OCIClient("https://registry-1.docker.io", "library/alpine", {})
    client.token = "hub-only-test-token"
    stamp, source, digest = client.tag_evidence("latest")

    assert stamp == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert source == "oci-image-created-fallback"
    assert digest == "sha256:" + hashlib.sha256(_manifest_response().body).hexdigest()
    assert ["mirror.gcr.io" in request.full_url for request in calls] == [False, True]
    warnings = [line for line in capsys.readouterr().err.splitlines() if "warning:" in line]
    assert len(warnings) == 1 and "mirror.gcr.io" in warnings[0]
    assert "registry-1.docker.io" in warnings[0] and "3600" in warnings[0]


def test_docker_hub_redirect_target_429_does_not_fall_back_to_mirror(monkeypatch):
    calls: list[str] = []
    response_url = "https://redirect.example/v2/library/alpine/manifests/latest"

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        raise _http_error(429, url=response_url, ratelimit_remaining="0;w=3600")

    monkeypatch.setattr(registry, "_urlopen", open_request)
    with pytest.raises(registry.RegistryRateLimitedError) as info:
        registry._OCIClient("https://registry-1.docker.io", "library/alpine", {}).tag_evidence("latest")

    assert info.value.url == response_url
    assert calls == ["https://registry-1.docker.io/v2/library/alpine/manifests/latest"]


def test_docker_hub_mirror_manifest_rejects_body_digest_mismatch(monkeypatch):
    body = b'{"annotations":{"org.opencontainers.image.created":"2026-01-02T03:04:05Z"}}'

    def open_request(request, *, timeout):
        if "registry-1.docker.io" in request.full_url:
            raise _http_error(429, url=request.full_url, ratelimit_remaining="0;w=3600")
        return _Response(body, {"docker-content-digest": "sha256:" + "0" * 64})

    monkeypatch.setattr(registry, "_urlopen", open_request)
    client = registry._OCIClient("https://registry-1.docker.io", "library/alpine", {})
    with pytest.raises(
        registry.RegistryError,
        match=r"mirror\.gcr\.io returned a manifest whose body does not match its docker-content-digest header",
    ):
        client.tag_evidence("latest")


def test_docker_hub_mirror_manifest_requires_digest_header(monkeypatch):
    body = b'{"annotations":{"org.opencontainers.image.created":"2026-01-02T03:04:05Z"}}'

    def open_request(request, *, timeout):
        if "registry-1.docker.io" in request.full_url:
            raise _http_error(429, url=request.full_url, ratelimit_remaining="0;w=3600")
        return _Response(body, {})

    monkeypatch.setattr(registry, "_urlopen", open_request)
    client = registry._OCIClient("https://registry-1.docker.io", "library/alpine", {})
    with pytest.raises(
        registry.RegistryError,
        match=r"mirror\.gcr\.io returned a manifest without a valid sha256 docker-content-digest header",
    ):
        client.tag_evidence("latest")


def test_docker_hub_first_authenticated_manifest_429_body_falls_back(monkeypatch, capsys):
    calls: list[urllib.request.Request] = []

    def open_request(request, *, timeout):
        calls.append(request)
        if "registry-1.docker.io" in request.full_url:
            if not any(name.casefold() == "authorization" for name in request.headers):
                raise _http_error(
                    401, url=request.full_url,
                    www_authenticate='Bearer realm="https://auth.docker.io/token", service="registry.docker.io"',
                )
            raise _http_error(
                429, url=request.full_url,
                body=b'{"errors":[{"code":"TOOMANYREQUESTS","message":"pull rate limit"}]}',
                ratelimit_limit="100;w=3600", ratelimit_remaining="0;w=3600",
            )
        if "auth.docker.io/token" in request.full_url:
            return _Response(b'{"token":"fresh-hub-token"}')
        assert "mirror.gcr.io" in request.full_url
        assert not any(name.casefold() == "authorization" for name in request.headers)
        return _manifest_response()

    monkeypatch.setattr(registry, "_urlopen", open_request)
    client = registry._OCIClient("https://registry-1.docker.io", "library/alpine", {})
    assert client.token is None
    stamp, source, digest = client.tag_evidence("latest")

    assert stamp == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert source == "oci-image-created-fallback"
    assert digest == "sha256:" + hashlib.sha256(_manifest_response().body).hexdigest()
    assert sum("registry-1.docker.io" in request.full_url for request in calls) == 2
    assert sum("auth.docker.io/token" in request.full_url for request in calls) == 1
    assert sum("mirror.gcr.io" in request.full_url for request in calls) == 1
    warnings = [line for line in capsys.readouterr().err.splitlines() if "warning:" in line]
    assert len(warnings) == 1 and "mirror.gcr.io" in warnings[0]
    assert "registry-1.docker.io" in warnings[0] and "3600" in warnings[0]


def test_docker_hub_auth_token_429_does_not_fall_back_to_manifest_mirror(monkeypatch):
    calls: list[str] = []

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        if "registry-1.docker.io" in request.full_url:
            raise _http_error(
                401, url=request.full_url,
                www_authenticate='Bearer realm="https://auth.docker.io/token", service="registry.docker.io"',
            )
        assert "auth.docker.io/token" in request.full_url
        raise _http_error(429, url=request.full_url, ratelimit_remaining="0;w=3600")

    monkeypatch.setattr(registry, "_urlopen", open_request)
    with pytest.raises(registry.RegistryRateLimitedError) as info:
        registry._OCIClient(
            "https://registry-1.docker.io", "library/alpine", {},
        ).tag_evidence("latest")

    assert info.value.url is not None and "auth.docker.io/token" in info.value.url
    assert len(calls) == 2
    assert "registry-1.docker.io" in calls[0] and "auth.docker.io/token" in calls[1]


def test_docker_hub_manifest_unreachable_falls_back_to_mirror(monkeypatch, capsys):
    calls: list[str] = []

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        if "registry-1.docker.io" in request.full_url:
            raise urllib.error.URLError("fixture unreachable")
        return _manifest_response()

    monkeypatch.setattr(registry, "_urlopen", open_request)
    stamp, _source, _digest = registry._OCIClient(
        "https://registry-1.docker.io", "library/alpine", {},
    ).tag_evidence("latest")

    assert stamp == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert len(calls) == 2 and "mirror.gcr.io" in calls[1]
    warning = capsys.readouterr().err
    assert "unreachable" in warning and "mirror.gcr.io" in warning


def test_ghcr_manifest_429_does_not_fall_back(monkeypatch, capsys):
    calls: list[str] = []

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        raise _http_error(429, url=request.full_url)

    monkeypatch.setattr(registry, "_urlopen", open_request)
    with pytest.raises(registry.RegistryRateLimitedError) as info:
        registry._OCIClient("https://ghcr.io", "acme/app", {}).tag_evidence("latest")

    assert "ghcr.io" in str(info.value) and len(calls) == 1
    assert "mirror.gcr.io" not in capsys.readouterr().err


def test_hub_tag_listing_never_falls_back_to_incomplete_mirror_listing(monkeypatch):
    calls: list[str] = []

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        raise _http_error(429, url=request.full_url)

    monkeypatch.setattr(registry, "_urlopen", open_request)
    client = registry._OCIClient("https://registry-1.docker.io", "library/node", {})
    # Design pin from 2026-12-05 measurements: the {version}-slim, >=26,<27
    # template has 128 Docker Hub matches but only 55 mirror matches. Using the
    # mirror listing would silently hide eligible versions, so iter_pages must
    # keep today's primary-registry failure behavior.
    with pytest.raises(registry.RegistryRateLimitedError):
        list(client.iter_pages())
    assert len(calls) == 1 and "mirror.gcr.io" not in calls[0]


def test_mirror_429_names_mirror_and_chains_the_original_hub_error(monkeypatch):
    primary_error: registry.RegistryRateLimitedError | None = None
    original_rate_limited = registry._rate_limited

    def rate_limited(url, headers):
        nonlocal primary_error
        error = original_rate_limited(url, headers)
        if "registry-1.docker.io" in url:
            primary_error = error
        return error

    monkeypatch.setattr(registry, "_rate_limited", rate_limited)

    def open_request(request, *, timeout):
        if "registry-1.docker.io" in request.full_url:
            raise _http_error(429, url=request.full_url, ratelimit_remaining="0;w=3600")
        raise _http_error(
            429, url=request.full_url,
            body=b"TOOMANYREQUESTS: Google upstream quota exceeded",
        )

    monkeypatch.setattr(registry, "_urlopen", open_request)
    with pytest.raises(registry.RegistryError) as info:
        registry._OCIClient("https://registry-1.docker.io", "library/alpine", {}).tag_evidence("latest")

    assert "mirror.gcr.io" in str(info.value) and "TOOMANYREQUESTS" in str(info.value)
    assert "3600" not in str(info.value) and info.value.__cause__ is primary_error


def test_manifest_fallback_warning_is_deduplicated_per_registry_and_reason(monkeypatch, capsys):
    def open_request(request, *, timeout):
        if "registry-1.docker.io" in request.full_url:
            raise _http_error(429, url=request.full_url, ratelimit_remaining="0;w=3600")
        return _manifest_response()

    monkeypatch.setattr(registry, "_urlopen", open_request)
    client = registry._OCIClient("https://registry-1.docker.io", "library/alpine", {})
    client.tag_evidence("3.20")
    client.tag_evidence("3.21")

    warnings = [line for line in capsys.readouterr().err.splitlines() if "warning:" in line]
    assert len(warnings) == 1


def test_token_env_preserves_hub_429_without_mirror_fallback(monkeypatch):
    monkeypatch.setenv("CMRU_HUB_TEST_TOKEN", "test-token")
    calls: list[str] = []

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        raise _http_error(429, url=request.full_url, ratelimit_remaining="0;w=3600")

    monkeypatch.setattr(registry, "_urlopen", open_request)
    with pytest.raises(registry.RegistryRateLimitedError) as info:
        registry._OCIClient(
            "https://registry-1.docker.io", "library/alpine", {"token_env": "CMRU_HUB_TEST_TOKEN"},
        ).tag_evidence("latest")

    assert len(calls) == 1 and "registry-1.docker.io" in str(info.value)


def test_authorized_request_retries_short_retry_after_then_succeeds(monkeypatch):
    calls: list[int] = []
    sleeps: list[float] = []

    def once(self, url, headers=None):
        calls.append(1)
        if len(calls) < 3:
            raise registry.RegistryRateLimitedError("slow down", retry_after=0)
        return b"ok", {}

    monkeypatch.setattr(registry._OCIClient, "_authorized_request_once", once)
    monkeypatch.setattr(registry, "_sleep", sleeps.append)
    assert _client()._authorized_request("https://registry.example/x") == (b"ok", {})
    assert len(calls) == 3 and sleeps == [1, 1]


@pytest.mark.parametrize("retry_after", [None, registry.MAX_RETRY_AFTER_SECONDS + 1, 2])
def test_authorized_request_surfaces_unretryable_or_exhausted_429(monkeypatch, retry_after):
    calls: list[int] = []
    sleeps: list[float] = []

    def once(self, url, headers=None):
        calls.append(1)
        raise registry.RegistryRateLimitedError("limited", retry_after=retry_after)

    monkeypatch.setattr(registry._OCIClient, "_authorized_request_once", once)
    monkeypatch.setattr(registry, "_sleep", sleeps.append)
    with pytest.raises(registry.RegistryRateLimitedError):
        _client()._authorized_request("https://registry.example/x")
    if retry_after == 2:
        assert len(calls) == registry.MAX_RATE_LIMIT_RETRIES + 1 and len(sleeps) == registry.MAX_RATE_LIMIT_RETRIES
    else:
        assert len(calls) == 1 and sleeps == []


def test_authorized_request_once_maps_429_before_auth_challenge(monkeypatch):
    monkeypatch.setattr(
        registry, "_urlopen",
        lambda *_a, **_k: (_ for _ in ()).throw(_http_error(429, ratelimit_remaining="0;w=3600", www_authenticate='Bearer realm="https://auth/x"')),
    )
    with pytest.raises(registry.RegistryRateLimitedError) as info:
        _client()._authorized_request_once("https://registry.example/x")
    assert info.value.window == 3600


def test_request_budget_counts_plain_and_authorized_request_chokepoints(monkeypatch):
    calls: list[str] = []
    with pytest.raises(ValueError, match="positive integer"):
        registry.RequestBudget(0)

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        return _Response(b"ok")

    monkeypatch.setattr(registry, "_urlopen", open_request)
    registry.install_request_budget(registry.RequestBudget(2))
    registry._request("https://registry.example/plain")
    client = _client()
    client.token = "hub-only-test-token"
    client._authorized_request_once("https://registry.example/authorized")

    with pytest.raises(registry.RegistryRequestBudgetExceeded) as info:
        registry._request("https://registry.example/over-budget")
    assert info.value.budget == 2 and info.value.requests == 2
    assert registry.request_count() == 2 and len(calls) == 2


def test_request_budget_counts_redirect_hop_on_urlopen(monkeypatch):
    calls: list[str] = []

    def build_opener(handler):
        return _RedirectThenSuccessOpener(handler, calls)

    monkeypatch.setattr(registry.urllib.request, "build_opener", build_opener)
    registry.install_request_budget(registry.RequestBudget(2))
    registry._count_registry_request()  # The initial HTTP hop is counted by the caller.
    with registry._urlopen(urllib.request.Request("https://registry.example/start"), timeout=1) as response:
        assert response.read() == b"ok"

    assert registry.request_count() == 2
    assert calls == ["https://registry.example/start", "https://registry.example/final"]


def test_request_budget_redirect_refusal_names_destination_before_following(monkeypatch):
    calls: list[str] = []

    def build_opener(handler):
        return _RedirectThenSuccessOpener(handler, calls)

    monkeypatch.setattr(registry.urllib.request, "build_opener", build_opener)
    registry.install_request_budget(registry.RequestBudget(1))
    registry._count_registry_request()
    with pytest.raises(registry.RegistryRequestBudgetExceeded) as info:
        registry._urlopen(urllib.request.Request("https://registry.example/start"), timeout=1)

    assert str(info.value) == (
        "registry request budget 1 reached while following a redirect to "
        "https://registry.example/final"
    )
    assert registry.request_count() == 1
    assert calls == ["https://registry.example/start"]


def test_redirect_handler_does_not_count_when_parent_declines_redirect(monkeypatch):
    monkeypatch.setattr(
        urllib.request.HTTPRedirectHandler,
        "redirect_request",
        lambda *_args, **_kwargs: None,
    )
    registry.install_request_budget(registry.RequestBudget(1))
    handler = registry._RegistryRedirectHandler()

    assert handler.redirect_request(
        urllib.request.Request("https://registry.example/start"),
        None, 302, "Found", {}, "https://registry.example/final",
    ) is None
    assert registry.request_count() == 0


def test_request_budget_interrupting_manifest_fallback_stays_a_budget_error(monkeypatch):
    calls: list[str] = []

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        raise _http_error(429, url=request.full_url, ratelimit_remaining="0;w=3600")

    monkeypatch.setattr(registry, "_urlopen", open_request)
    registry.install_request_budget(registry.RequestBudget(1))
    client = registry._OCIClient("https://registry-1.docker.io", "library/alpine", {})
    client.token = "hub-only-test-token"

    with pytest.raises(registry.RegistryRequestBudgetExceeded) as info:
        client.tag_evidence("latest")

    assert info.value.budget == 1 and info.value.requests == 1
    assert len(calls) == 1 and "registry-1.docker.io" in calls[0]


# --- newest-first OCI scan ------------------------------------------------------------------

def _scan(monkeypatch, tags: list[str], stamps: dict[str, datetime], cutoff, constraint="*"):
    asked: list[str] = []
    monkeypatch.setattr(_pages_hook(monkeypatch), "iter_pages", lambda _self: [list(tags)])

    def stamp(_self, tag):
        asked.append(tag)
        return stamps[tag], "fixture"

    monkeypatch.setattr(registry._OCIClient, "tag_evidence", lambda self, tag: (*stamp(self, tag), "sha256:" + "a" * 64))
    found = registry.oci_candidates({"image": "ghcr.io/acme/app", "tag": "v{version}"}, constraint, cutoff)
    return found, asked


def test_cutoff_scan_stops_at_newest_eligible_version(monkeypatch):
    stamps = {f"v1.{minor}.0": OLD for minor in range(10)}
    stamps["v1.11.0"] = FRESH
    found, asked = _scan(
        monkeypatch, [*stamps, "latest"], stamps, NOW - timedelta(days=14),
    )
    assert asked == ["v1.11.0", "v1.9.0"]
    assert set(found) == {"1.11.0", "1.9.0"}


def test_cutoff_scan_examines_everything_when_nothing_is_eligible(monkeypatch):
    stamps = {"v1.0.0": FRESH, "v1.1.0": FRESH}
    found, asked = _scan(monkeypatch, list(stamps), stamps, NOW - timedelta(days=14))
    assert asked == ["v1.1.0", "v1.0.0"] and set(found) == {"1.0.0", "1.1.0"}


def test_cutoff_scan_finishes_a_group_of_equal_versions_before_stopping(monkeypatch):
    stamps = {"v1.0": FRESH, "v1.0.0": OLD, "v0.9.0": OLD}
    found, asked = _scan(monkeypatch, list(stamps), stamps, NOW - timedelta(days=14))
    assert sorted(asked) == ["v1.0", "v1.0.0"]
    assert set(found) == {"1.0", "1.0.0"}


@pytest.mark.parametrize("old_tag, new_tag", [("v1.1.0", "1.1.0"), ("1.1.0", "v1.1.0")])
def test_cutoff_scan_falls_back_when_merged_spelling_is_too_new(monkeypatch, old_tag, new_tag):
    # Two spellings of one version normalise to the same key; the merge keeps the newest
    # stamp (too new), so the scan must continue to the older eligible version.
    stamps = {old_tag: OLD, new_tag: FRESH, "1.0.0": OLD, "0.9.0": OLD}
    asked: list[str] = []
    monkeypatch.setattr(_pages_hook(monkeypatch), "iter_pages", lambda _self: [list(stamps)])
    monkeypatch.setattr(
        registry._OCIClient, "tag_evidence",
        lambda _self, tag: (asked.append(tag) or stamps[tag], "fixture", "sha256:" + "a" * 64),
    )
    found = registry.oci_candidates(
        {"image": "ghcr.io/acme/app", "tag": "{version}"}, "*", NOW - timedelta(days=14),
    )
    assert set(asked) == {old_tag, new_tag, "1.0.0"}
    assert found["1.1.0"].released_at == FRESH
    assert found["1.0.0"].released_at == OLD


def test_candidates_forwards_cutoff_only_to_oci(monkeypatch):
    seen: list[object] = []
    monkeypatch.setattr(registry, "oci_candidates", lambda source, constraint, cutoff=None: seen.append(cutoff) or {})
    assert registry.candidates("oci", {"image": "x/y", "tag": "{version}"}, "*", NOW) == {}
    assert seen == [NOW]
    monkeypatch.setattr(registry, "pypi_candidates", lambda source, constraint: {"k": 1})
    assert registry.candidates("pypi", {}, "*", NOW) == {"k": 1}


# --- _resolve_target wiring -----------------------------------------------------------------

def _oci_target(**extra):
    return {"mode": "single", "constraint": "*", "oci": {"image": "docker.io/library/alpine", "tag": "{version}"}, **extra}


def test_single_oci_target_gets_the_age_cutoff(monkeypatch):
    seen: list[tuple] = []

    def fake(source_type, source, constraint, *extra):
        seen.append(extra)
        return {"1.0.0": registry.Candidate("1.0.0", OLD, "fixture", "1.0.0")}

    monkeypatch.setattr(versions, "candidates", fake)
    result = versions._resolve_target("oci.alpine", _oci_target(), age_window_days=14, resolved_at=NOW, owner="root")
    assert result.version == "1.0.0"
    assert seen == [(NOW - timedelta(days=14),)]


def test_semver_oci_digest_opt_out_does_not_add_manifest_requests(monkeypatch):
    digest = "sha256:" + "a" * 64
    requests: list[str] = []

    class Response:
        def __init__(self):
            self.headers = {
                "docker-content-digest": digest,
                "last-modified": "Tue, 01 Sep 2026 00:00:00 GMT",
            }

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit=-1):
            return b"{}"

    def open_manifest(request, *, timeout):
        requests.append(request.full_url)
        return Response()

    monkeypatch.setattr(registry._OCIClient, "iter_pages", lambda _self: [["v1.2.3"]])
    monkeypatch.setattr(registry, "_urlopen", open_manifest)
    results = []
    request_counts = []
    for oci in (
        {"image": "ghcr.io/acme/app", "tag": "v{version}"},
        {
            "image": "ghcr.io/acme/app", "tag": "v{version}", "digest": False,
            "reason": "Upstream does not publish digest records.",
        },
    ):
        registry.reset_request_state()
        registry.install_request_budget(registry.RequestBudget(10))
        results.append(versions._resolve_target(
            "oci.app", {"mode": "single", "constraint": "*", "oci": oci},
            age_window_days=0, resolved_at=NOW, owner="project",
        ))
        request_counts.append(registry.request_count())

    assert request_counts == [1, 1]
    assert len(requests) == 2
    assert results[0].sources["oci"].digest == digest
    assert results[1].sources["oci"].digest is None
    assert results[1].digest_reason == "Upstream does not publish digest records."


def test_multi_source_target_keeps_the_full_scan(monkeypatch):
    seen: list[tuple] = []

    def fake(source_type, source, constraint, *extra):
        seen.append(extra)
        return {"1.0.0": registry.Candidate("1.0.0", OLD, "fixture", "1.0.0")}

    monkeypatch.setattr(versions, "candidates", fake)
    target = {
        "mode": "aligned", "constraint": "*",
        "oci": {"image": "docker.io/library/alpine", "tag": "{version}"},
        "pypi": {"name": "alpine", "registry": "https://pypi.org"},
    }
    versions._resolve_target("oci.alpine", target, age_window_days=14, resolved_at=NOW, owner="root")
    assert seen == [(), ()]


def test_resolve_target_reports_rate_limit_as_distinct_error(monkeypatch):
    def limited(*_args):
        raise registry.RegistryRateLimitedError("HTTP 429", window=3600)

    monkeypatch.setattr(versions, "candidates", limited)
    with pytest.raises(versions.VersionsRateLimitedError, match="oci.alpine.*HTTP 429"):
        versions._resolve_target("oci.alpine", _oci_target(), age_window_days=14, resolved_at=NOW, owner="root")
    assert issubclass(versions.VersionsRateLimitedError, versions.VersionsPrerequisiteError)


def test_cli_exit_code_five_for_rate_limits(monkeypatch):
    for error in (versions.VersionsRateLimitedError("limited"), registry.RegistryRateLimitedError("limited")):
        monkeypatch.setattr(versions, "_dispatch_versions", lambda _args, _e=error: (_ for _ in ()).throw(_e))
        with pytest.raises(CliFailure) as info:
            versions._run_versions(types.SimpleNamespace(), None)
        assert info.value.exit_code == versions.exit_codes.RATE_LIMITED == 5


# --- resume store ---------------------------------------------------------------------------

def _result(target_id: str = "oci.alpine", resolved_at: datetime = NOW) -> versions.TargetResult:
    return versions.TargetResult(
        target_id=target_id, version="3.20.1", resolved_at=resolved_at,
        age_cutoff=resolved_at - timedelta(days=14),
        sources={"oci": registry.Candidate("3.20.1", OLD, "oci-registry-last-modified", "3.20.1", "sha256:" + "a" * 64)},
        override=True, reason="why", expires="2026-12-01", owner="root", age_window_days=14,
        record_digest=True, resolved_regime="released",
    )


def test_resume_path_uses_xdg_cache_then_home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    first = versions._resume_path(tmp_path / "cmru.toml")
    assert first.parent == tmp_path / "xdg" / "cmru"
    assert first != versions._resume_path(tmp_path / "other.toml")
    monkeypatch.delenv("XDG_CACHE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert versions._resume_path(tmp_path / "cmru.toml").parent == Path.home() / ".cache" / "cmru"


def test_resume_store_round_trip_and_staleness(tmp_path):
    path = tmp_path / "state" / "resume.json"
    store = versions._ResumeStore(path, NOW)
    assert store.entries == {}
    fingerprint = store.fingerprint({"mode": "single", "resolved": {"version": "old"}}, 14, "root")
    assert fingerprint == store.fingerprint({"mode": "single"}, 14, "root")
    assert fingerprint != store.fingerprint({"mode": "single"}, 7, "root")
    store.put("root", fingerprint, _result())

    again = versions._ResumeStore(path, NOW + timedelta(hours=23))
    assert again.get("root", "oci.alpine", fingerprint) == _result()
    assert again.get("root", "oci.alpine", "other") is None
    assert again.get("project", "oci.alpine", fingerprint) is None
    assert again.get("root", "missing", fingerprint) is None
    assert versions._ResumeStore(path, NOW + timedelta(hours=25)).get("root", "oci.alpine", fingerprint) is None

    again.entries[again._key("root", "oci.alpine")]["result"] = {"target_id": "oci.alpine"}
    assert again.get("root", "oci.alpine", fingerprint) is None
    again.clear()
    again.clear()
    assert not path.exists()


def test_resume_store_fingerprint_separates_resolved_regimes(tmp_path):
    store = versions._ResumeStore(tmp_path / "resume.json", NOW)
    target = {"mode": "single"}
    released = store.fingerprint(target, 14, "root", "released")
    dev_build = store.fingerprint(target, 14, "root", "dev-build")

    assert released != dev_build
    assert store.fingerprint(target, 14, "root") == released

    store.put("root", dev_build, _result())
    assert store.get("root", "oci.alpine", released) is None

    store.put("root", released, _result())
    assert store.get("root", "oci.alpine", dev_build) is None


def test_legacy_semver_oci_resume_without_digest_policy_is_resolved_again(monkeypatch, tmp_path):
    store = versions._ResumeStore(tmp_path / "resume.json", NOW)
    target = _oci_target()
    legacy = versions._result_record(_result())
    legacy.pop("record_digest")
    legacy.pop("digest_reason", None)
    legacy.pop("resolved_regime", None)
    fingerprint = versions._ResumeStore.fingerprint(target, 14, "root")
    store.entries[store._key("root", "oci.alpine")] = {
        "fingerprint": fingerprint, "result": legacy,
    }
    store.save()
    calls: list[str] = []
    monkeypatch.setattr(
        versions, "_resolve_target",
        lambda target_id, _target, **kwargs: (
            calls.append(target_id) or _result(target_id, kwargs["resolved_at"])
        ),
    )

    resolved = versions._resolve_targets(
        {"oci.alpine": target}, age_window_days=14, resolved_at=NOW,
        owner="root", resume=store,
    )

    assert calls == ["oci.alpine"]
    assert resolved["oci.alpine"].record_digest is True


def test_narrow_success_consumes_only_resolved_resume_entry(tmp_path):
    path = tmp_path / "resume.json"
    store = versions._ResumeStore(path, NOW)
    fingerprint = "same-config-fingerprint"
    for target_id in ("oci.a", "oci.b", "oci.c"):
        store.put("root", fingerprint, _result(target_id))
    store.put("demo", fingerprint, _result("oci.project"))
    before = json.loads(path.read_text(encoding="utf-8"))["entries"]

    store.finish_successful_resolve(
        {"oci.a": _result("oci.a")},
        {"demo": {"oci.project": _result("oci.project")}},
        target_ids={"oci.a", "oci.project"},
    )

    after = json.loads(path.read_text(encoding="utf-8"))["entries"]
    assert set(after) == {store._key("root", "oci.b"), store._key("root", "oci.c")}
    assert after[store._key("root", "oci.b")] == before[store._key("root", "oci.b")]
    assert after[store._key("root", "oci.c")] == before[store._key("root", "oci.c")]


@pytest.mark.parametrize("content", ["not json", json.dumps({"schema": 2, "entries": {"a": {}}}),
                                     json.dumps({"schema": 1, "entries": []}), json.dumps([1])])
def test_resume_store_ignores_unusable_files(tmp_path, content):
    path = tmp_path / "resume.json"
    path.write_text(content, encoding="utf-8")
    assert versions._ResumeStore(path, NOW).entries == {}


def test_resume_store_save_failure_is_not_fatal(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    store = versions._ResumeStore(blocker / "resume.json", NOW)
    store.put("root", "fp", _result())
    assert len(store.entries) == 1


# --- partial progress and rerun -------------------------------------------------------------

def _forge(*target_ids: str):
    targets = {target_id: _oci_target() for target_id in target_ids}
    return types.SimpleNamespace(versions={"targets": targets}, projects={})


def test_rate_limit_saves_partial_results_and_rerun_resumes(monkeypatch, tmp_path, capsys):
    forge = _forge("oci.a", "oci.b", "oci.c")
    store = versions._ResumeStore(tmp_path / "resume.json", NOW)
    calls: list[str] = []

    def first_run(target_id, target, **kwargs):
        calls.append(target_id)
        if target_id == "oci.c":
            raise versions.VersionsRateLimitedError("target 'oci.c': HTTP 429")
        return _result(target_id, kwargs["resolved_at"])

    monkeypatch.setattr(versions, "_resolve_target", first_run)
    with pytest.raises(versions.VersionsRateLimitedError) as info:
        versions._resolve_all_for_command(forge, [], resolved_at=NOW, resume=store)
    message = str(info.value)
    assert "2 target(s) resolved and saved" in message and str(store.path) in message and "rerun" in message
    assert calls == ["oci.a", "oci.b", "oci.c"]

    calls.clear()
    monkeypatch.setattr(versions, "_resolve_target", lambda target_id, target, **kw: calls.append(target_id) or _result(target_id, kw["resolved_at"]))
    later = versions._ResumeStore(store.path, NOW + timedelta(hours=1))
    root, projects, declarations = versions._resolve_all_for_command(
        forge, [], resolved_at=NOW + timedelta(hours=1), resume=later,
    )
    assert calls == ["oci.c"] and set(root) == {"oci.a", "oci.b", "oci.c"}
    assert "reused 2 target(s)" in capsys.readouterr().err


def _resolve_counting(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(
        versions, "_resolve_target",
        lambda target_id, target, **kw: calls.append(target_id) or _result(target_id, kw["resolved_at"]),
    )
    return calls


def _run(targets, store, at=NOW):
    return versions._resolve_targets(targets, age_window_days=14, resolved_at=at, owner="root", resume=store)


def test_rolling_targets_are_never_saved_or_reused(monkeypatch, tmp_path):
    calls = _resolve_counting(monkeypatch)
    rolling = {"mode": "single", "constraint": "*", "oci": {"image": "x/y", "tag": "latest", "selection": "rolling"}}
    store = versions._ResumeStore(tmp_path / "r.json", NOW)
    _run({"oci.r": rolling, "oci.s": _oci_target()}, store)
    assert list(store.entries) == [store._key("root", "oci.s")]
    later = versions._ResumeStore(store.path, NOW + timedelta(hours=1))
    calls.clear()
    _run({"oci.r": rolling, "oci.s": _oci_target()}, later, NOW + timedelta(hours=1))
    assert calls == ["oci.r"]


def test_override_expiring_inside_the_window_is_rechecked(monkeypatch, tmp_path):
    calls = _resolve_counting(monkeypatch)
    soon = _oci_target(version="3.20.1", reason="r", expires="2026-11-06")
    far = _oci_target(version="3.20.1", reason="r", expires="2026-12-01")
    store = versions._ResumeStore(tmp_path / "r.json", NOW)
    _run({"oci.soon": soon, "oci.far": far}, store)
    assert list(store.entries) == [store._key("root", "oci.far")]
    later = versions._ResumeStore(store.path, NOW + timedelta(hours=1))
    calls.clear()
    _run({"oci.soon": soon, "oci.far": far}, later, NOW + timedelta(hours=1))
    assert calls == ["oci.soon"]


def test_dry_run_store_writes_nothing_a_real_resolve_could_reuse(monkeypatch, tmp_path):
    calls = _resolve_counting(monkeypatch)
    path = tmp_path / "r.json"
    dry = versions._ResumeStore(path, NOW, persist=False)
    _run({"oci.a": _oci_target()}, dry)
    assert not path.exists() and dry.entries
    real = versions._ResumeStore(path, NOW)
    calls.clear()
    _run({"oci.a": _oci_target()}, real)
    assert calls == ["oci.a"]


def test_dry_run_rate_limit_message_does_not_claim_a_saved_file(monkeypatch, tmp_path):
    monkeypatch.setattr(versions, "_resolve_target", lambda *a, **k: (_ for _ in ()).throw(versions.VersionsRateLimitedError("429")))
    store = versions._ResumeStore(tmp_path / "r.json", NOW, persist=False)
    with pytest.raises(versions.VersionsRateLimitedError, match="nothing saved"):
        versions._resolve_all_for_command(_forge("oci.a"), [], resolved_at=NOW, resume=store)


def test_rate_limit_without_resume_store_propagates_unchanged(monkeypatch):
    monkeypatch.setattr(versions, "_resolve_target", lambda *a, **k: (_ for _ in ()).throw(versions.VersionsRateLimitedError("plain")))
    with pytest.raises(versions.VersionsRateLimitedError, match="^plain$"):
        versions._resolve_all_for_command(_forge("oci.a"), [], resolved_at=NOW)


def test_resolve_targets_without_resume_does_not_touch_the_cache(monkeypatch, capsys):
    monkeypatch.setattr(versions, "_resolve_target", lambda target_id, target, **kw: _result(target_id, kw["resolved_at"]))
    results = versions._resolve_targets(
        {"oci.a": _oci_target()}, age_window_days=14, resolved_at=NOW, owner="root",
    )
    assert set(results) == {"oci.a"} and capsys.readouterr().err == ""


# --- KI-229: the effective age window is per target ---------------------------------------

def test_target_zero_window_resolves_a_freshly_published_version(monkeypatch, tmp_path):
    """KI-229: `age_window_days = 0` accepts a version published yesterday.

    An own tool or own release is supposed to be the latest, so its target opts
    out of the minimum age (`0`), while a neighbouring target keeps the project's
    window and still refuses the same fresh release. This fails if the target's
    own window is not what `_resolve_target` compares against.
    """
    # The own artifact was published yesterday, the external tool 30 days ago:
    # both targets resolve in one command, each under its own window.
    releases = {
        "ghcr.io/acme/own": {"1.0.0": registry.Candidate("1.0.0", FRESH, "fixture")},
        "ghcr.io/acme/tool": {"0.9.0": registry.Candidate("0.9.0", OLD, "fixture")},
    }
    seen: list[str] = []

    def _candidates(_family, source, _constraint, *_args):
        seen.append(source["image"])
        return releases[source["image"]]

    monkeypatch.setattr(versions, "candidates", _candidates)
    own = {"mode": "single", "constraint": "*", "age_window_days": 0, "oci": {"image": "ghcr.io/acme/own", "tag": "{version}"}}
    external = {"mode": "single", "constraint": "*", "oci": {"image": "ghcr.io/acme/tool", "tag": "{version}"}}

    results = versions._resolve_targets(
        {"oci.own": own, "oci.tool": external}, age_window_days=14, resolved_at=NOW, owner="root",
    )
    assert results["oci.own"].version == "1.0.0"
    assert results["oci.own"].age_window_days == 0
    assert results["oci.own"].age_cutoff == NOW
    assert results["oci.tool"].version == "0.9.0"
    assert results["oci.tool"].age_window_days == 14
    assert results["oci.tool"].age_cutoff == NOW - timedelta(days=14)

    # The same two targets, with only the fresh own-artifact release published:
    # the default-window target refuses alone, the `0` target still resolves.
    releases["ghcr.io/acme/tool"] = {"1.0.0": registry.Candidate("1.0.0", FRESH, "fixture")}
    with pytest.raises(versions.VersionsError, match="no age-eligible version"):
        versions._resolve_targets({"oci.tool": external}, age_window_days=14, resolved_at=NOW, owner="root")
    assert versions._resolve_targets(
        {"oci.own": own}, age_window_days=14, resolved_at=NOW, owner="root",
    )["oci.own"].version == "1.0.0"


def test_zero_window_still_records_its_digest_and_cutoff(monkeypatch):
    """A `0` target reports normally: it records the digest and a real cutoff."""
    digest = "sha256:" + "a" * 64
    rolling = {
        "mode": "single", "constraint": "*", "age_window_days": 0,
        "oci": {"image": "ghcr.io/acme/own", "tag": "latest", "selection": "rolling"},
    }
    monkeypatch.setattr(versions, "oci_rolling_candidate", lambda _source: registry.Candidate(
        "latest", FRESH, "oci-registry-last-modified", "latest", digest,
    ))
    result = versions._resolve_targets(
        {"oci.own": rolling}, age_window_days=14, resolved_at=NOW, owner="project",
    )["oci.own"]
    assert result.age_window_days == 0
    assert result.state()["sources"]["oci"]["digest"] == digest
    assert versions._result_record(result)["age_window_days"] == 0
    assert versions._result_record(result)["age_cutoff"] == "2026-11-05T12:00:00Z"

    monkeypatch.setattr(versions, "oci_rolling_candidate", lambda _source: registry.Candidate(
        "latest", FRESH, "oci-registry-last-modified", "latest", digest,
    ))
    with pytest.raises(versions.VersionsError, match="rolling OCI tag 'latest' is newer than the 14-day age cutoff"):
        versions._resolve_targets(
            {"oci.own": {**rolling, "age_window_days": 14}}, age_window_days=14, resolved_at=NOW, owner="project",
        )


def test_resume_fingerprint_changes_with_the_effective_window(monkeypatch, tmp_path):
    """KI-229: editing a target's window must invalidate its resume entry."""
    monkeypatch.setattr(versions, "_resolve_target", lambda target_id, target, **kw: _result(target_id, kw["resolved_at"]))
    target = {**_oci_target(), "age_window_days": 0}
    store = versions._ResumeStore(tmp_path / "r.json", NOW)
    _run({"oci.a": target}, store)
    cached = versions._ResumeStore(store.path, NOW + timedelta(hours=1))
    calls = _resolve_counting(monkeypatch)
    _run({"oci.a": target}, cached, NOW + timedelta(hours=1))
    assert calls == [], "an unchanged window must reuse the cached result"

    calls.clear()
    _run({"oci.a": {**_oci_target(), "age_window_days": 7}}, cached, NOW + timedelta(hours=1))
    assert calls == ["oci.a"], "a changed window must re-resolve instead of reusing"
    assert (versions._ResumeStore.fingerprint(target, 0, "root")
            != versions._ResumeStore.fingerprint({**_oci_target(), "age_window_days": 7}, 14, "root"))


def test_project_level_zero_window_is_still_refused(monkeypatch):
    """A project-wide `0` would exempt every external target at once, so it stays refused."""
    with pytest.raises(versions.VersionsError, match="positive integer"):
        versions._age_window({"age_window_days": 0})
