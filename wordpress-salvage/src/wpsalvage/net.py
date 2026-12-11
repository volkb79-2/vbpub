"""HTTP fetching: politeness, manual redirect handling, robots, actionable errors."""

from __future__ import annotations

import io
import time
import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import requests
import urllib3

from .errors import FetchError, RobotsDisallowed
from .urls import Site

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DEFAULT_UA = "wpsalvage/0.1 (+site salvage; respects robots.txt)"
MAX_REDIRECTS = 5


@dataclass
class Response:
    url: str
    final_url: str
    status: int
    content_type: str | None
    body: bytes
    headers: dict[str, str]
    redirects: list[str] = field(default_factory=list)

    @property
    def size(self) -> int:
        return len(self.body)


class Fetcher:
    """One session; robots per origin; redirects followed hop by hop."""

    def __init__(self, site: Site, *, user_agent: str = DEFAULT_UA,
                 delay: float = 0.2, timeout: float = 30.0,
                 insecure: bool = False, ignore_robots: bool = False,
                 max_response_bytes: int = 64 << 20, retries: int = 3):
        self.site = site
        self.delay = delay
        self.timeout = timeout
        self.insecure = insecure
        self.ignore_robots = ignore_robots
        self.max_response_bytes = max_response_bytes
        self.retries = retries
        self.requests_made = 0

        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": user_agent,
            "Accept": "*/*",
            "Accept-Language": "de,en;q=0.8,*;q=0.5",
        })
        adapter = requests.adapters.HTTPAdapter(
            max_retries=0, pool_connections=8, pool_maxsize=8)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last_request = 0.0
        self._ua = user_agent

    # ---------------- robots ----------------

    def _robots_for(self, url: str) -> urllib.robotparser.RobotFileParser | None:
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        rp = urllib.robotparser.RobotFileParser()
        robots_url = origin + "/robots.txt"
        try:
            resp = self._single_request(robots_url, raise_on_4xx=False)
        except FetchError:
            self._robots[origin] = None
            return None
        if resp.status >= 400:
            self._robots[origin] = None
            return None
        rp.parse(io.StringIO(resp.body.decode("utf-8", "replace")).readlines())
        self._robots[origin] = rp
        return rp

    def allowed(self, url: str) -> tuple[bool, str]:
        if self.ignore_robots:
            return True, "robots.txt ignored (--ignore-robots)"
        rp = self._robots_for(url)
        if rp is None:
            return True, "no robots.txt"
        return (rp.can_fetch(self._ua, url), "robots.txt")

    # ---------------- requests ----------------

    def _throttle(self) -> None:
        if self.delay <= 0:
            return
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

    def _single_request(self, url: str, raise_on_4xx: bool = True) -> Response:
        last: FetchError | None = None
        for attempt in range(1, self.retries + 1):
            self._throttle()
            try:
                r = self.session.get(url, timeout=self.timeout,
                                     verify=not self.insecure, stream=True,
                                     allow_redirects=False)
            except requests.exceptions.SSLError as exc:
                raise FetchError(
                    url, "TLS verification failed",
                    hint=("if the certificate is expired or self-signed and you "
                          "accept that risk, re-run with --insecure")) from exc
            except requests.exceptions.Timeout:
                last = FetchError(url, f"timeout after {self.timeout:g}s",
                                  hint="raise --timeout for a slow origin")
            except requests.exceptions.ConnectionError as exc:
                msg = str(exc)
                if "NameResolution" in msg or "getaddrinfo" in msg:
                    last = FetchError(url, "DNS lookup failed",
                                      hint="check the hostname; the domain may no longer resolve")
                elif "Connection refused" in msg:
                    last = FetchError(url, "connection refused",
                                      hint="check scheme and port")
                else:
                    last = FetchError(url, "connection error",
                                      hint="check network access and that the host is reachable")
            except requests.exceptions.RequestException as exc:
                last = FetchError(url, f"{type(exc).__name__}: {exc}")
            else:
                self._last_request = time.monotonic()
                self.requests_made += 1
                if r.status_code >= 500 and attempt < self.retries:
                    r.close()
                    time.sleep(0.5 * attempt)
                    last = FetchError(url, f"HTTP {r.status_code}", r.status_code)
                    continue
                body = bytearray()
                try:
                    for chunk in r.iter_content(128 << 10):
                        body.extend(chunk)
                        if len(body) > self.max_response_bytes:
                            raise FetchError(
                                url, f"larger than --max-response-bytes "
                                     f"({self.max_response_bytes} bytes)",
                                hint="raise --max-response-bytes if you need this file")
                except requests.exceptions.RequestException as exc:
                    raise FetchError(url, f"truncated response ({type(exc).__name__})",
                                     hint="the connection dropped mid-body; re-run to resume") from exc
                finally:
                    r.close()

                resp = Response(
                    url=url, final_url=url, status=r.status_code,
                    content_type=r.headers.get("Content-Type"),
                    body=bytes(body), headers=dict(r.headers),
                )
                location = r.headers.get("Location")
                if 300 <= r.status_code < 400 and location:
                    resp.headers["_location"] = urljoin(url, location)
                if r.status_code >= 400 and raise_on_4xx:
                    raise FetchError(url, f"HTTP {r.status_code}", r.status_code,
                                     self._hint_for(r.status_code))
                return resp

            if attempt < self.retries:
                time.sleep(0.5 * attempt)
        raise last or FetchError(url, "unreachable")

    def _hint_for(self, status: int) -> str | None:
        if status == 401:
            return "needs a login; only public content can be salvaged"
        if status == 403:
            return ("blocked: the origin may be rate-limiting or behind a WAF; "
                    "try a slower --delay or a different --user-agent")
        if status == 404:
            return "referenced but missing on the origin (dangling link)"
        if status == 429:
            return "rate limited; increase --delay substantially"
        if status >= 500:
            return "origin error; retry later or lower the request rate"
        return None

    def get(self, url: str) -> Response:
        """Fetch a URL, checking robots.txt at every redirect hop."""
        hops: list[str] = []
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            allowed, reason = self.allowed(current)
            if not allowed:
                raise RobotsDisallowed(f"robots.txt disallows {current}", reason)
            resp = self._single_request(current)
            location = resp.headers.pop("_location", None)
            if location is None:
                if hops:
                    resp.redirects = hops
                    resp.final_url = current
                return resp
            if not self.site.is_internal(location):
                raise FetchError(
                    current, f"redirects off-site to {location}",
                    hint="off-site redirects are refused; the origin may be a captive "
                         "portal, a CDN shim or a login wall")
            hops.append(current)
            current = location
        raise FetchError(url, f"more than {MAX_REDIRECTS} redirects",
                         hint="redirect loop; check the origin's canonical host")
