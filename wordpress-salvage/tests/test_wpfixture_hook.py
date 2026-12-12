"""The seed hook's diagnosis, not just its failure class.

The fixture stack once failed every retry with
`docker operation failed (exit 1)`: the command and its stderr were discarded,
so the operator could not tell a missing image from a bad config. These tests
pin the message shape that replaced it.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

HOOK = Path(__file__).parent / "wpfixture" / "hooks" / "post_compose_seed.py"


def _hook():
    spec = importlib.util.spec_from_file_location("post_compose_seed_unit", HOOK)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Result:
    def __init__(self, returncode=0, stdout=b"", stderr=b""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_failure_names_the_command_and_the_stderr_tail(monkeypatch):
    hook = _hook()
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return _Result(returncode=1, stderr=b"Error response from daemon: No such image: wordpress:test\n")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    with pytest.raises(hook.ProvisionError) as caught:
        hook._run(["docker", "inspect", "a b"])
    message = str(caught.value)
    assert "docker inspect 'a b' failed (exit 1)" in message
    assert "No such image: wordpress:test" in message
    assert calls == [["docker", "inspect", "a b"]]


def test_the_stderr_tail_is_bounded(monkeypatch):
    hook = _hook()
    monkeypatch.setattr(
        hook.subprocess, "run",
        lambda *a, **k: _Result(returncode=2, stderr=b"x" * 5000 + b"THE-END"),
    )
    with pytest.raises(hook.ProvisionError) as caught:
        hook._run(["docker", "compose", "up"])
    message = str(caught.value)
    assert "THE-END" in message
    assert len(message) < 3000, "the stderr tail must stay bounded"


WXR = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:wp="http://wordpress.org/export/1.2/">
  <channel>
    <wp:wxr_version>1.2</wp:wxr_version>
    <wp:term><wp:term_id>11</wp:term_id><wp:term_slug>menu-a</wp:term_slug>
      <wp:term_taxonomy>nav_menu</wp:term_taxonomy></wp:term>
    <wp:term><wp:term_id>11</wp:term_id><wp:term_slug>menu-a</wp:term_slug>
      <wp:term_taxonomy>nav_menu</wp:term_taxonomy></wp:term>
    <wp:term><wp:term_id>12</wp:term_id><wp:term_slug>menu-b</wp:term_slug>
      <wp:term_taxonomy>nav_menu</wp:term_taxonomy></wp:term>
    <item><wp:post_type>page</wp:post_type></item>
    <item><wp:post_type>nav_menu_item</wp:post_type></item>
  </channel>
</rss>
"""


def test_wxr_counts_distinct_menu_terms_not_occurrences():
    # `wp export` repeats a nav_menu term beside every item that references it;
    # counting occurrences read 4 menus where the site has 2.
    hook = _hook()
    counts = hook._wxr_counts(WXR.encode("utf-8"))
    assert counts["menus"] == 2
    assert counts["pages"] == 1
    assert counts["menu_items"] == 1


def test_staged_payload_is_readable_by_the_webserver_uid(tmp_path):
    # `docker cp` preserves the mode and owner this process wrote with, and WordPress
    # tests uploads with `is_readable` as uid 33. Under a restrictive umask the images
    # landed 600/uid-1003 and EVERY media upload failed with "Specified file failed
    # upload test" -- measured 2026-12-12 on a pristine stack brought up under umask
    # 077, i.e. the fixture's result depended on the caller's shell.
    hook = _hook()
    content = tmp_path / "content"
    content.mkdir()
    (content / "seed.php").write_text("<?php\n")
    payload = tmp_path / "payload"

    previous = hook.os.umask(0o077)
    try:
        hook._stage_payload(payload, content)
    finally:
        hook.os.umask(previous)

    for path in (payload, *payload.rglob("*")):
        if path.is_dir():
            assert path.stat().st_mode & 0o011 == 0o011, f"{path} is not traversable by others"
        else:
            assert path.stat().st_mode & 0o004 == 0o004, f"{path} is not readable by others"
    # the generated images are exactly the files the upload test rejects
    for name in ("harbor-small.png", "harbor-large.png", "archive-only.png"):
        assert (payload / name).stat().st_mode & 0o444 == 0o444


def _probe_error(hook, message, *, returncode=1, wp_args=("core", "is-installed")):
    error = hook.ProvisionError(message)
    error.returncode = returncode
    error.wp_args = wp_args
    return error


def test_installed_reads_the_probe_exit_status_not_the_message_prose(monkeypatch):
    # The pristine verdict is the one the old substring test could NOT see: the
    # pinned WP-CLI halts 1 with no diagnostic, and the only stderr line is an
    # unrelated PHP warning. Measured 2026-12-12 through this hook's own docker
    # invocation (pristine 1/silent, bad password 1/"Error: ...", absent database
    # 1/"Error: ...", installed 0/silent).
    hook = _hook()
    monkeypatch.setattr(hook, "_wp", lambda *args: b"")
    assert hook._installed({}, None) is True

    pristine = (
        "docker run ... wp --path=/var/www/html core is-installed failed (exit 1)\n"
        "stderr tail:\n"
        '[12-Dec-2026 01:57:27 UTC] PHP Warning:  Undefined array key "HTTP_HOST" '
        "in /var/www/html/wp-includes/functions.php on line 6344"
    )

    def pristine_site(*args):
        raise _probe_error(hook, pristine)

    monkeypatch.setattr(hook, "_wp", pristine_site)
    assert hook._installed({}, None) is False

    for message in (
        "wp --path=/var/www/html core is-installed failed (exit 1)\n"
        "stderr tail:\nError: Error establishing a database connection.",
        "wp --path=/var/www/html core is-installed failed (exit 1)\n"
        "stderr tail:\nError: Cannot select database.",
    ):
        def reported(*args, _message=message):
            raise _probe_error(hook, _message)

        monkeypatch.setattr(hook, "_wp", reported)
        with pytest.raises(hook.ProvisionError):
            hook._installed({}, None)


def test_installed_keeps_a_failure_that_happened_before_the_probe(monkeypatch):
    # Two conditions used to collapse into "pristine": any error whose TEXT
    # contained "not installed", and any error at all from `_wp` (which also
    # fails in docker inspect, the private-network identity and the secret read,
    # before WP-CLI runs). Only this probe, and only its silent exit 1, is the
    # not-installed verdict.
    hook = _hook()

    def docker_trouble(*args):
        raise _probe_error(
            hook,
            "docker inspect failed (exit 1)\nstderr tail:\n"
            "Error response from daemon: image is not installed on this host",
            wp_args=None,
        )

    monkeypatch.setattr(hook, "_wp", docker_trouble)
    with pytest.raises(hook.ProvisionError):
        hook._installed({}, None)

    def other_subcommand(*args):
        raise _probe_error(
            hook,
            "wp --path=/var/www/html core version failed (exit 1)\n"
            "stderr tail:\nError: WordPress is not installed.",
            wp_args=("core", "version"),
        )

    monkeypatch.setattr(hook, "_wp", other_subcommand)
    with pytest.raises(hook.ProvisionError):
        hook._installed({}, None)

    def docker_never_started(*args):
        # `docker run` failed before WP-CLI ran, but `_wp` still stamps wp_args and
        # the exit status can be 1: Docker's own diagnostic must not read as the
        # probe's silent pristine verdict (review re-check, 2026-12-12).
        raise _probe_error(
            hook,
            "docker run --rm ... wordpress:cli... wp --path=/var/www/html "
            "core is-installed failed (exit 1)\n"
            "stderr tail:\ndocker: Cannot connect to the Docker daemon at "
            "unix:///var/run/docker.sock. Is the docker daemon running?",
        )

    monkeypatch.setattr(hook, "_wp", docker_never_started)
    with pytest.raises(hook.ProvisionError):
        hook._installed({}, None)
