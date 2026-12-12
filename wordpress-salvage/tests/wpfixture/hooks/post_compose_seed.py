"""Install and seed the disposable WordPress site from CIU's post_compose hook.

WordPress 6.9.4 does not ship WP-CLI. The pinned wordpress:cli image therefore
runs as a one-shot `docker run` after CIU starts the declared services. It
shares only the running WordPress container's declared volumes and joins the
private network discovered from `docker inspect`; this keeps WP-CLI out of the
stack's service graph while using CIU for all stack lifecycle and governance.
The admin password is read through ctx.secret_file and supplied to WP-CLI's
stdin prompt. The database password is passed only in the child process
environment. Neither secret is printed or placed in command arguments.

The seed marker is a WordPress option. A repeated `ciu up` verifies it and
skips the destructive fixture reset, while still applying permalink settings
and refreshing the normalized WXR export. The hook prints only non-secret
progress and returns only non-secret state.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import shlex
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from pathlib import Path

template_revision: int = 1

_WXR = {"wp": "http://wordpress.org/export/1.2/"}
_MARKER = "wpfixture_seed_revision"


class ProvisionError(RuntimeError):
    """A setup or export operation failed without exposing a credential.

    ``returncode`` and ``wp_args`` are the STRUCTURAL facts about a failed
    WP-CLI call: which subcommand ran and how it exited. Callers discriminate on
    those, never on the prose of our own composed message.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.returncode: int | None = None
        self.wp_args: tuple[str, ...] | None = None


def _root(config: dict) -> dict:
    root = config.get("wpfixture")
    if not isinstance(root, dict):
        raise ProvisionError("missing [wpfixture] config")
    return root


def _run(args: list[str], *, input: bytes | None = None, env: dict | None = None) -> bytes:
    try:
        result = subprocess.run(
            args,
            input=input,
            env=env,
            capture_output=True,
            timeout=600,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProvisionError(f"{args[0]} operation failed ({type(exc).__name__})") from exc
    if result.returncode:
        # The failing command and a BOUNDED stderr tail are the diagnosis: the
        # old message ("docker operation failed (exit 1)") hid which operation
        # failed and why, and every retry became a manual hunt. The tail is
        # truncated (2000 bytes) rather than dumped: Docker/WP-CLI output can
        # carry site or DB data, and this message lands in the hook log.
        command = " ".join(shlex.quote(part) for part in args)
        stderr = (result.stderr or b"")[-2000:].decode("utf-8", "replace").strip()
        detail = f"{command} failed (exit {result.returncode})"
        if stderr:
            detail += f"\nstderr tail:\n{stderr}"
        error = ProvisionError(detail)
        error.returncode = result.returncode
        raise error
    return result.stdout


def _container(config: dict) -> str:
    return f"{_root(config)['container_prefix']}-wordpress"


def _network(container: str) -> str:
    # Since B2 WordPress is attached to TWO networks: the private DB bridge and
    # the CIU per-worktree bridge the live runner joins. WP-CLI belongs on the
    # PRIVATE one (it needs db, never the runner), so select by identity instead
    # of requiring exactly one -- the old assertion would now refuse every run.
    raw = _run(["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", container])
    try:
        networks = json.loads(raw)
    except ValueError as exc:
        raise ProvisionError("cannot parse WordPress network identity") from exc
    if not isinstance(networks, dict):
        raise ProvisionError("WordPress network identity is not a JSON object")
    private = [name for name in networks if "private" in name.lower()]
    if len(private) != 1:
        raise ProvisionError(
            "WordPress must be attached to exactly one private network (got %r)" % (sorted(networks),)
        )
    return private[0]


def _secret(ctx, name: str) -> str:
    value = Path(ctx.secret_file(name)).read_text(encoding="utf-8").rstrip("\r\n")
    if not value:
        raise ProvisionError(f"secret {name!r} is empty")
    return value


def _wp(config: dict, ctx, *args: str, stdin: bytes | None = None) -> bytes:
    root = _root(config)
    container = _container(config)
    network = _network(container)
    db_password = _secret(ctx, "db_password")
    env_values = os.environ.copy()
    env_values.update(
        {
            "WORDPRESS_DB_HOST": "db:3306",
            "WORDPRESS_DB_NAME": root["db_name"],
            "WORDPRESS_DB_USER": root["db_user"],
            "WORDPRESS_DB_PASSWORD": db_password,
            "WPFIXTURE_BASE_URL": root["base_url"],
            "HOME": "/tmp",
        }
    )
    # Governance owns the slice; a spawned one-shot must not land beside
    # production in Docker's default slice. Refuse rather than guess a tier.
    tier = os.environ.get("CGROUP_PARENT_DEV_BACKGROUND")
    if not tier:
        raise ProvisionError(
            "CGROUP_PARENT_DEV_BACKGROUND is unset; run `eval \"$(ciu env print)\"` "
            "before ciu up so the WP-CLI one-shot is placed on the host tier"
        )
    command = [
        "docker", "run", "--rm", "--volumes-from", container,
        "--network", network, "--user", "33:33", "--cgroup-parent", tier,
    ]
    for key in (
        "WORDPRESS_DB_HOST", "WORDPRESS_DB_NAME", "WORDPRESS_DB_USER",
        "WORDPRESS_DB_PASSWORD", "WPFIXTURE_BASE_URL", "HOME",
    ):
        command.extend(("--env", key))
    command.extend((root["cli_image"], "wp", "--path=/var/www/html", *args))
    try:
        return _run(command, input=stdin, env=env_values)
    except ProvisionError as exc:
        # Which subcommand failed is a fact about this call, not a judgement on
        # the child's output: `_installed` needs it to tell the probe's own
        # verdict from a docker/secret/network failure that happened before
        # WP-CLI ever ran.
        exc.wp_args = tuple(args)
        raise


def _png(width: int, height: int, colors: tuple[bytes, bytes]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    midpoint = height // 2
    rows = (b"\0" + colors[0] * width) * midpoint
    rows += (b"\0" + colors[1] * width) * (height - midpoint)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def _stage_payload(directory: Path, content: Path) -> None:
    shutil.copytree(content, directory, dirs_exist_ok=True)
    harbor = (b"\xe7\xa0\x72", b"\x23\x51\x6b")
    images = {
        "harbor-small.png": _png(320, 180, harbor),
        "harbor-large.png": _png(640, 360, harbor),
        "archive-only.png": _png(160, 90, (b"\x9b\x65\x48", b"\xeb\xd5\xa8")),
    }
    for name, data in images.items():
        (directory / name).write_bytes(data)
    # The payload is read by uid 33 (www-data) inside the WordPress container,
    # and `docker cp` preserves both the mode and the owner this process wrote
    # with. Under a restrictive umask the files land mode 600 and owned by the
    # caller, so WordPress's upload test (`is_readable`, wp-admin/includes/
    # file.php:930) rejects every image with "Specified file failed upload test"
    # -- measured 2026-12-12 on a pristine stack brought up under umask 077.
    # The fixture owns this tree, so make its modes a fact of the fixture rather
    # than of the caller's shell.
    for path in (directory, *directory.rglob("*")):
        path.chmod(0o755 if path.is_dir() else 0o644)


def _wxr_counts(data: bytes) -> dict[str, int]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ProvisionError("WP-CLI output is not valid WXR XML") from exc
    channel = root.find("channel")
    if channel is None or channel.findtext("wp:wxr_version", namespaces=_WXR) != "1.2":
        raise ProvisionError("WP-CLI output is missing the WXR 1.2 channel")
    types = Counter(item.findtext("wp:post_type", namespaces=_WXR) for item in channel.findall("item"))
    # `wp export` emits a menu's `wp:term` element once at the top level and
    # again beside the items that reference it, so counting OCCURRENCES read 4
    # menus where the site has 2 (and the seed manifest says 2). Count distinct
    # terms: the guard is about the fixture, not about WP's export layout.
    menu_terms = {
        (term.findtext("wp:term_id", namespaces=_WXR), term.findtext("wp:term_slug", namespaces=_WXR))
        for term in channel.findall("wp:term", _WXR)
        if term.findtext("wp:term_taxonomy", namespaces=_WXR) == "nav_menu"
    }
    menus = len(menu_terms)
    return {
        "pages": types["page"], "menus": menus,
        "menu_items": types["nav_menu_item"], "media": types["attachment"],
        "posts": types["post"],
    }


def _normalize_wxr(data: bytes) -> bytes:
    # WP-CLI writes the current wall-clock time as channel pubDate. Fix only
    # that generated field; seeded post dates and all exported content remain.
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ProvisionError("WP-CLI output is not valid WXR XML") from exc
    channel = root.find("channel")
    if channel is None:
        raise ProvisionError("WP-CLI output is missing the WXR channel")
    pub_date = channel.find("pubDate")
    if pub_date is not None:
        pub_date.text = "Thu, 01 Jan 1970 00:00:00 +0000"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def _installed(config: dict, ctx) -> bool:
    # `wp core is-installed` answers with its EXIT STATUS: installed, or not. It
    # is the truth; the pre-B1 `eval get_option(siteurl)` raised on a pristine
    # stack and no fixture could ever reach `core install`.
    #
    # The not-installed verdict prints NOTHING, and every real failure prints
    # WP-CLI's own `Error:` line. MEASURED 2026-12-12 through this hook's own
    # docker invocation, against the pinned wordpress:cli-3.0.1 image:
    #   pristine (tables absent) : exit 1, no `Error:` (one unrelated PHP warning)
    #   bad database password    : exit 1, "Error: Error establishing a database connection."
    #   named database absent    : exit 1, "Error: Cannot select database."
    #   installed                : exit 0, no output
    # The old test matched the WORDS "not installed" in the message, which the
    # real pristine verdict does not contain -- so it aborted the hook before
    # `core install` -- and which an unrelated error could contain.
    try:
        _wp(config, ctx, "core", "is-installed")
    except ProvisionError as exc:
        # ONLY this probe, and only its silent non-zero verdict. A WP-CLI
        # failure that reports itself, or anything that failed before WP-CLI
        # ran (docker inspect, the private network, the secret read), is a real
        # error and must propagate: returning False here would send run() into
        # the destructive fresh-install branch.
        if (
            exc.wp_args == ("core", "is-installed")
            and exc.returncode == 1
            and not _wp_error_line(exc)
            and not _docker_diagnostic(exc)
        ):
            return False
        raise
    return True


_WP_CLI_ERROR = "Error:"
# A failed `docker run` stamps `wp_args` too, because `_wp` cannot see whether the
# container ever started. Docker's own client and daemon diagnostics are how a
# failure that never reached WP-CLI announces itself; they are not the probe's
# verdict (which is silent), so they must never be read as "pristine".
_DOCKER_DIAGNOSTICS = ("docker:", "Error response from daemon:", "OCI runtime exec failed:")


def _wp_error_line(exc: ProvisionError) -> bool:
    """Whether the child reported a WP-CLI failure (`Error: ...`).

    WP-CLI prints fatal errors as `Error:` and returns non-zero; the pristine
    `is_installed` verdict is `WP_CLI::halt(1)` with no message (the pinned
    image's `vendor/wp-cli/core-command/src/Core_Command.php`). A PHP warning
    (`PHP Warning:` / `Warning:`) is not an error line.
    """
    for line in str(exc).splitlines():
        if line.strip().startswith(_WP_CLI_ERROR):
            return True
    return False


def _docker_diagnostic(exc: ProvisionError) -> bool:
    """Whether Docker itself reported the failure (the container may never have run)."""
    for line in str(exc).splitlines():
        if line.strip().startswith(_DOCKER_DIAGNOSTICS):
            return True
    return False


def validate_config(config: dict, ctx) -> list:
    """Ensure the test endpoint and fixed host publication agree."""
    root = config.get("wpfixture")
    if not isinstance(root, dict):
        return ["missing [wpfixture] table"]
    problems = []
    if root.get("base_url") != "http://wordpress":
        problems.append("wpfixture.base_url must be the canonical service origin http://wordpress")
    if "port" in root:
        problems.append("wpfixture.port is retired: the fixture publishes no host port")
    if "@sha256:" not in root.get("cli_image", ""):
        problems.append("wpfixture.cli_image must use a pinned tag@sha256 reference")
    return problems


def run(config: dict, ctx) -> dict:
    root = _root(config)
    if not ctx.wait_healthy("db", timeout_s=300.0):
        raise ProvisionError("db did not become healthy in time")
    if not ctx.wait_healthy("wordpress", timeout_s=300.0):
        raise ProvisionError("wordpress did not become healthy in time")

    if not _installed(config, ctx):
        admin_password = _secret(ctx, "admin_password")
        _wp(
            config,
            ctx,
            "core", "install",
            f"--url={root['base_url']}",
            f"--title={root['title']}",
            f"--admin_user={root['admin_user']}",
            f"--admin_email={root['admin_email']}",
            "--skip-email", "--prompt=admin_password",
            stdin=(admin_password + "\n").encode("utf-8"),
        )

    marker = _wp(config, ctx, "eval", f"echo get_option('{_MARKER}', '') === '{root['seed_revision']}' ? 'yes' : 'no';")
    seeded = marker.decode("utf-8", errors="replace").strip() == "yes"
    output_dir = Path(ctx.stack_dir) / "out"
    manifest_path = output_dir / "manifest.json"
    if not seeded:
        _run(["docker", "exec", _container(config), "sh", "-ec", "rm -rf /var/www/html/.wpfixture"])
        with tempfile.TemporaryDirectory(prefix="wpfixture-seed-") as temp:
            payload = Path(temp) / "payload"
            _stage_payload(payload, Path(ctx.stack_dir) / "content")
            _run(["docker", "cp", str(payload), f"{_container(config)}:/var/www/html/.wpfixture"])
        seed_json = _wp(config, ctx, "eval-file", "/var/www/html/.wpfixture/seed.php", f"--user={root['admin_user']}")
        try:
            manifest = json.loads(seed_json)
        except ValueError as exc:
            raise ProvisionError("seed script did not return a JSON manifest") from exc
        if manifest.get("base_url", "").rstrip("/") != root["base_url"]:
            raise ProvisionError("seeded WordPress URL does not match configured base URL")
        _atomic_write(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2).encode() + b"\n")
        _wp(config, ctx, "option", "update", _MARKER, root["seed_revision"])
        print("[WP-FIXTURE] WordPress content seeded", flush=True)
    elif not manifest_path.is_file():
        raise ProvisionError("seed marker exists but out/manifest.json is missing")
    else:
        print("[WP-FIXTURE] seed marker present; content unchanged", flush=True)

    _wp(config, ctx, "rewrite", "structure", "/%postname%/", "--hard")
    wxr = _normalize_wxr(_wp(config, ctx, "export", "--stdout", "--skip_authors", "--quiet"))
    counts = _wxr_counts(wxr)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = {
        "pages": len(manifest["pages"]), "menus": len(manifest["menus"]),
        "media": len(manifest["media"]), "posts": len(manifest["posts"]),
        "menu_items": sum(len(menu["items"]) for menu in manifest["menus"]),
    }
    if counts != expected:
        raise ProvisionError(f"WXR counts differ from the seed manifest: {counts} (expected {expected})")
    digest = hashlib.sha256(wxr).hexdigest()
    _atomic_write(output_dir / "export.xml", wxr)
    manifest["export_sha256"] = digest
    manifest["export_counts"] = counts
    _atomic_write(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2).encode() + b"\n")
    print(f"[WP-FIXTURE] exported WXR 1.2 sha256={digest} counts={counts}", flush=True)
    return {"provision.seeded": {"value": True, "persist": "state"}}
