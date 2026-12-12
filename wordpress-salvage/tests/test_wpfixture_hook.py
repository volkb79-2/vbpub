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


def test_installed_reads_exit_status_and_keeps_connection_errors(monkeypatch):
    hook = _hook()
    calls = []

    def installed(*args):
        calls.append(args)

    monkeypatch.setattr(hook, "_wp", installed)
    assert hook._installed({}, None) is True

    def not_installed(*args):
        raise hook.ProvisionError("wp core is-installed failed (exit 1): not installed")

    monkeypatch.setattr(hook, "_wp", not_installed)
    assert hook._installed({}, None) is False

    def authentication(*args):
        raise hook.ProvisionError("wp core is-installed failed (exit 1): database authentication failed")

    monkeypatch.setattr(hook, "_wp", authentication)
    with pytest.raises(hook.ProvisionError):
        hook._installed({}, None)

    def database(*args):
        raise hook.ProvisionError("wp core is-installed failed (exit 1): database connection refused")

    monkeypatch.setattr(hook, "_wp", database)
    with pytest.raises(hook.ProvisionError):
        hook._installed({}, None)
