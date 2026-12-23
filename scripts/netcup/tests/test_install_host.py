"""Tests for install-host.py: pure logic, settings loader, identity
auto-gen, the interactive fill-in helpers, and the HTTP client - all mocked/
local, no live netcup calls."""
from __future__ import annotations

import io
import json
import re
import shlex
import stat
import subprocess
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from cli_extended import CliFailure, CliOutput, CliRuntime, UsageError

from case_harness import SERVER_RECORD, run_install_host
from conftest import FakeHTTPResponse


DEBIAN_PACKAGE_ROOT = Path(__file__).resolve().parents[2] / "debian-install-v2"


# --- pure helpers --------------------------------------------------------

HOOK = "https://mm.example.test/hooks/abcDEF123xyz"


def test_redact_secrets_masks_mattermost_webhook_url(install_host_mod):
    out = install_host_mod._redact_secrets(f"POST failed for {HOOK} (retrying)")
    assert "abcDEF123xyz" not in out
    assert "REDACTED_MATTERMOST_WEBHOOK_URL" in out


SUB = "https://mm.example.test/chat/sub/hooks/SUBSECRET99"


@pytest.mark.parametrize("wrapped", [
    SUB, SUB + ".", SUB + "?x=1", SUB + "#frag", f"'{SUB}'", f'"{SUB}"', f"see {SUB}, ok",
])
def test_redact_secrets_masks_subpath_and_wrapped_webhook_urls(install_host_mod, wrapped):
    out = install_host_mod._redact_secrets(wrapped)
    assert "SUBSECRET99" not in out and "sub/hooks" not in out


def test_log_redaction_masks_subpath_url_and_the_exact_configured_value(install_host_mod, monkeypatch):
    import netcup_scp_client as client
    monkeypatch.setenv("MATTERMOST_WEBHOOK_URL", "https://odd.example.test/not-a-hook-path/TOKEN777")
    out = client._redact_for_log({"a": f"x {SUB} y", "b": "z https://odd.example.test/not-a-hook-path/TOKEN777"})
    assert "SUBSECRET99" not in json.dumps(out) and "TOKEN777" not in json.dumps(out)
    assert "TOKEN777" not in install_host_mod._redact_secrets("curl https://odd.example.test/not-a-hook-path/TOKEN777")


def test_dict_with_webhook_key_registers_the_value_for_later_masking(install_host_mod):
    import netcup_scp_client as client
    client._KNOWN_WEBHOOK_URLS.clear()
    client._redact_for_log({"mattermost_webhook_url": "https://x.test/odd/ZZTOP55"})
    assert "ZZTOP55" not in install_host_mod._redact_secrets("err at https://x.test/odd/ZZTOP55 failed")
    client._KNOWN_WEBHOOK_URLS.clear()


def test_log_redaction_masks_webhook_key_and_embedded_url(install_host_mod):
    import netcup_scp_client as client
    red = client._redact_for_log(
        {"MATTERMOST_WEBHOOK_URL": HOOK, "note": f"see {HOOK}", "list": [HOOK]}
    )
    assert "abcDEF123xyz" not in json.dumps(red)


def test_strip_jsonc_comments_line_and_block(install_host_mod):
    text = '{\n  "a": 1, // comment\n  "b": /* block */ 2\n}'
    parsed = json.loads(install_host_mod._strip_jsonc_comments(text))
    assert parsed == {"a": 1, "b": 2}


def test_strip_jsonc_comments_preserves_urls_in_strings(install_host_mod):
    text = '{"customScript": "curl -fsSL https://example.com/x.sh | bash"}'
    parsed = json.loads(install_host_mod._strip_jsonc_comments(text))
    assert "https://example.com/x.sh" in parsed["customScript"]


def test_redact_for_log_masks_sensitive_keys(install_host_mod):
    data = {"rootPassword": "secret", "nested": {"access_token": "tok"}, "ok": "visible"}
    redacted = install_host_mod._redact_for_log(data)
    assert redacted["rootPassword"] == "***REDACTED***"
    assert redacted["nested"]["access_token"] == "***REDACTED***"
    assert redacted["ok"] == "visible"


def test_redact_for_log_masks_custom_script_by_length(install_host_mod):
    redacted = install_host_mod._redact_for_log({"customScript": "abcde"})
    assert "REDACTED" in redacted["customScript"]
    assert "len=5" in redacted["customScript"]


def test_expand_payload_placeholders_substitutes_controller_ssh_pubkey(install_host_mod, monkeypatch):
    monkeypatch.setenv("CONTROLLER_SSH_PUBKEY", "ssh-ed25519 AAAAtest vbpub-controller-ephemeral")
    payload = {"customScript": "CONTROLLER_SSH_PUBKEY='{{CONTROLLER_SSH_PUBKEY}}' python3 -"}
    expanded = install_host_mod._expand_payload_placeholders(payload)
    assert expanded["customScript"] == "CONTROLLER_SSH_PUBKEY='ssh-ed25519 AAAAtest vbpub-controller-ephemeral' python3 -"


def test_expand_payload_placeholders_rejects_producer_specific_markers(install_host_mod):
    payload = {"customScript": "NOTIFY_BACKEND='{{NOTIFY_BACKEND}}' python3 -"}
    with pytest.raises(ValueError, match="unsupported or unresolved"):
        install_host_mod._expand_payload_placeholders(payload)


def test_expand_payload_placeholders_warns_when_controller_ssh_pubkey_missing(install_host_mod, monkeypatch, capsys):
    monkeypatch.delenv("CONTROLLER_SSH_PUBKEY", raising=False)
    payload = {"customScript": "CONTROLLER_SSH_PUBKEY='{{CONTROLLER_SSH_PUBKEY}}' python3 -"}
    with pytest.raises(ValueError, match="no controller identity"):
        install_host_mod._expand_payload_placeholders(payload)


def test_expand_payload_placeholders_leaves_opaque_script_unchanged(install_host_mod):
    payload = {"customScript": "echo hello | python3 -"}
    assert install_host_mod._expand_payload_placeholders(payload) == payload


def _v2_script(config):
    import shlex
    return "REPO_BRANCH=main VBPUB_CONFIG_EXTRA_JSON=" + shlex.quote(json.dumps(config)) + " python3 -c pass"


def test_expand_refuses_retain_key_script_without_key_or_marker(install_host_mod):
    # LT-05 attempt 2: right branch, no placeholder -> the script could never install a key.
    payload = {"customScript": _v2_script({"retain_controller_ssh_key": True, "controller_ssh_pubkey": ""})}
    with pytest.raises(ValueError, match="could never install a key"):
        install_host_mod._expand_payload_placeholders(payload)


def test_expand_accepts_retain_key_script_with_marker_or_explicit_key(install_host_mod, monkeypatch):
    monkeypatch.setenv("CONTROLLER_SSH_PUBKEY", "ssh-ed25519 AAAAtest vbpub-controller-ephemeral")
    marker = {"customScript": _v2_script({"retain_controller_ssh_key": True, "controller_ssh_pubkey": "{{CONTROLLER_SSH_PUBKEY}}"})}
    assert "AAAAtest" in install_host_mod._expand_payload_placeholders(marker)["customScript"]
    explicit = {"customScript": _v2_script({"retain_controller_ssh_key": True, "controller_ssh_pubkey": "ssh-ed25519 AAAAx c"})}
    assert install_host_mod._expand_payload_placeholders(explicit) == explicit


def test_expand_ignores_scripts_that_do_not_retain_a_key(install_host_mod):
    payload = {"customScript": _v2_script({"retain_controller_ssh_key": False, "controller_ssh_pubkey": ""})}
    assert install_host_mod._expand_payload_placeholders(payload) == payload


def test_normalize_ssh_public_key_drops_comment(install_host_mod):
    assert install_host_mod._normalize_ssh_public_key("ssh-ed25519 AAAA... user@host") == "ssh-ed25519 AAAA..."


def test_extract_primary_ipv4_from_ipv4_addresses(install_host_mod):
    assert install_host_mod._extract_primary_ipv4({"ipv4Addresses": [{"ip": "1.2.3.4"}]}) == "1.2.3.4"


def test_extract_primary_ipv4_from_server_live_info(install_host_mod):
    details = {"serverLiveInfo": {"interfaces": [{"ipv4Addresses": ["5.6.7.8"]}]}}
    assert install_host_mod._extract_primary_ipv4(details) == "5.6.7.8"


def test_extract_primary_ipv4_none_when_absent(install_host_mod):
    assert install_host_mod._extract_primary_ipv4({}) is None


def test_render_identity_file_path_substitutes_host_and_date(install_host_mod, monkeypatch):
    class _FixedDatetime(install_host_mod.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 9, 8)

    monkeypatch.setattr(install_host_mod, "datetime", _FixedDatetime)
    rendered = install_host_mod._render_identity_file_path(
        "~/.ssh/vbpub-netcup-{host}-{date}-ed25519", "v1001.vxxu.de"
    )
    assert rendered == "~/.ssh/vbpub-netcup-v1001.vxxu.de-20260908-ed25519"


def test_render_identity_file_path_falls_back_to_unknown_host(install_host_mod):
    rendered = install_host_mod._render_identity_file_path("~/.ssh/vbpub-netcup-{host}-{date}-ed25519", None)
    assert "unknown-host" in rendered
    assert "{host}" not in rendered


def test_render_identity_file_path_passthrough_when_no_placeholders(install_host_mod):
    literal = "~/.ssh/some-explicit-key"
    assert install_host_mod._render_identity_file_path(literal, "v1001.vxxu.de") == literal


def test_render_identity_file_path_sanitizes_unsafe_host_characters(install_host_mod):
    rendered = install_host_mod._render_identity_file_path("{host}", "v1001/../vxxu de")
    assert rendered == "v1001-..-vxxu-de"
    assert "/" not in rendered
    assert " " not in rendered


def test_refuse_unrendered_attach_only_identity_rejects_host_placeholder(install_host_mod):
    """Adversarial-review regression: --attach-only must never silently
    generate a fresh key at a literal '{host}'/'{date}' path -- that key
    would never match anything on the host being attached to, exactly the
    SSH-monitoring failure mode this redesign exists to close."""
    with pytest.raises(CliFailure, match="per-host/per-date TEMPLATE"):
        install_host_mod._refuse_unrendered_attach_only_identity(
            "~/.ssh/vbpub-netcup-{host}-{date}-ed25519"
        )


def test_refuse_unrendered_attach_only_identity_rejects_date_placeholder(install_host_mod):
    with pytest.raises(CliFailure, match="per-host/per-date TEMPLATE"):
        install_host_mod._refuse_unrendered_attach_only_identity("~/.ssh/key-{date}")


def test_refuse_unrendered_attach_only_identity_allows_resolved_path(install_host_mod):
    install_host_mod._refuse_unrendered_attach_only_identity(
        "~/.ssh/vbpub-netcup-v1001.vxxu.de-20260908-ed25519"
    )  # must not raise


def test_attach_verb_is_ssh_only_and_never_generates_an_identity(
    install_host_mod, monkeypatch, capsys
):
    module = install_host_mod
    monkeypatch.setattr(module.netcup_scp_client, "load_env_file", lambda: None)
    monkeypatch.setattr(
        module,
        "_load_runtime_settings",
        lambda: {
            "ssh.user": "root",
            "ssh.identity_file": "~/.ssh/key-{host}-{date}",
            "ssh.poll_interval": 1.0,
            "ssh.attach_initial_delay": 0.0,
            "ssh.attach_max_wait_seconds": 30.0,
            "ssh.completion_wait_seconds": 60.0,
            "ssh.controller_local_key_retention": "retain",
        },
    )
    monkeypatch.delenv("NETCUP_SCP_API_SSH_IDENTITY_FILE", raising=False)
    monkeypatch.delenv("NETCUP_SCP_API_SERVER_ID", raising=False)
    monkeypatch.delenv("NETCUP_SCP_API_CONTROLLER_KEY_LOCAL_RETENTION", raising=False)
    events = []

    class FakeFollower:
        def __init__(self, **kwargs):
            events.append(("construct", kwargs))

        def start(self):
            events.append(("start", None))

        def stop(self):
            events.append(("stop", None))

    def unexpected(*_args, **_kwargs):
        raise AssertionError("attach must not authenticate or generate a key")

    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(module, "_SSHCustomScriptFollower", FakeFollower)
    monkeypatch.setattr(module, "_build_authenticated_client", unexpected)
    monkeypatch.setattr(module.netcup_scp_client, "configure_api", unexpected)
    monkeypatch.setattr(module, "_ensure_local_identity_file_exists", unexpected)
    monkeypatch.setattr(module, "_resolve_or_create_controller_identity", unexpected)
    monkeypatch.setattr(module.time, "sleep", interrupt)

    assert module.main(["attach", "--ssh-host", "host.example.test"]) == 130
    assert [event[0] for event in events] == ["construct", "start", "stop"]
    attach_options = events[0][1]
    assert attach_options["task_uuid"].startswith("attach-only-")
    assert attach_options["host"] == "host.example.test"
    assert attach_options["user"] == "root"
    assert attach_options["identity_file"] is None
    assert attach_options["poll_interval"] == 1.0
    assert attach_options["initial_delay"] == 0.0
    assert attach_options["max_wait_seconds"] == 30.0
    assert attach_options["simulate_disconnect_seconds"] is None
    output = capsys.readouterr()
    assert "Streaming until Ctrl-C." in output.out
    assert "Cancelled." in output.err


def test_peek_payload_host_label_prefers_hostname(install_host_mod, tmp_path):
    payload_path = tmp_path / "target-host.jsonc"
    payload_path.write_text('{\n  "serverId": 804027,\n  "hostname": "v1001.vxxu.de"\n}\n')
    assert install_host_mod._peek_payload_host_label(str(payload_path)) == "v1001.vxxu.de"


def test_peek_payload_host_label_falls_back_to_netcup_server_id(install_host_mod, tmp_path):
    payload_path = tmp_path / "target-host.jsonc"
    payload_path.write_text('{\n  "serverId": 804027\n}\n')
    assert install_host_mod._peek_payload_host_label(str(payload_path)) == "netcup804027"


def test_peek_payload_host_label_none_when_neither_field_present(install_host_mod, tmp_path):
    payload_path = tmp_path / "target-host.jsonc"
    payload_path.write_text('{\n  "diskName": "vda"\n}\n')
    assert install_host_mod._peek_payload_host_label(str(payload_path)) is None


def test_peek_payload_host_label_none_on_missing_file(install_host_mod, tmp_path):
    assert install_host_mod._peek_payload_host_label(str(tmp_path / "nope.jsonc")) is None


def test_peek_payload_host_label_none_on_invalid_json(install_host_mod, tmp_path):
    payload_path = tmp_path / "target-host.jsonc"
    payload_path.write_text("{ not valid json")
    assert install_host_mod._peek_payload_host_label(str(payload_path)) is None


def test_peek_payload_host_label_none_on_non_dict_json(install_host_mod, tmp_path):
    """Adversarial-review regression, 2026-09-08: valid JSON that isn't an
    object (e.g. a bare array) used to raise AttributeError from
    list.get() -- must degrade to None like every other malformed-payload
    case instead."""
    payload_path = tmp_path / "target-host.jsonc"
    payload_path.write_text("[1, 2, 3]")
    assert install_host_mod._peek_payload_host_label(str(payload_path)) is None


def test_build_ssh_cmd_base_with_identity(install_host_mod):
    cmd = install_host_mod._build_ssh_cmd_base("1.2.3.4", "root", "/tmp/key")
    assert cmd[-1] == "root@1.2.3.4"
    assert "-i" in cmd and "/tmp/key" in cmd
    assert "IdentitiesOnly=yes" in cmd


def test_build_ssh_cmd_base_without_identity(install_host_mod):
    cmd = install_host_mod._build_ssh_cmd_base("1.2.3.4", "root")
    assert "-i" not in cmd


def test_parse_iso_ts_handles_z_suffix(install_host_mod):
    dt = install_host_mod._parse_iso_ts("2026-01-01T00:00:00Z")
    assert dt is not None and dt.year == 2026


def test_parse_iso_ts_none_for_invalid(install_host_mod):
    assert install_host_mod._parse_iso_ts("not-a-date") is None
    assert install_host_mod._parse_iso_ts(None) is None


def test_find_active_task_for_server_prefers_image_task(install_host_mod, fake_client):
    tasks = [
        {"uuid": "a", "state": "FINISHED", "name": "old"},
        {"uuid": "b", "state": "RUNNING", "name": "Some other task", "startedAt": "2026-01-01T00:00:00Z"},
        {"uuid": "c", "state": "RUNNING", "name": "Image install", "startedAt": "2026-01-02T00:00:00Z"},
    ]
    client = fake_client(get_responses=[tasks])
    result = install_host_mod._find_active_task_for_server(client, 1)
    assert result["uuid"] == "c"


def test_find_active_task_for_server_none_when_all_terminal(install_host_mod, fake_client):
    client = fake_client(get_responses=[[{"uuid": "a", "state": "FINISHED"}]])
    assert install_host_mod._find_active_task_for_server(client, 1) is None


ATTEMPT_BOUND_409_GUIDANCE = (
    "Server is locked by an existing task. This install declares an "
    "attempt-token-bound completion marker, and Netcup does not expose the "
    "existing task's original attempt token, so refusing to reattach and "
    "monitor a task that cannot be proven to belong to this attempt. Before "
    "rerunning anything, inspect the task list for this server: GET "
    "/api/v1/tasks?serverId=42&limit=50 (the same list the presence-only "
    "reattach path uses). Identify the running or most recently finished "
    "image-install task and check its final state. If it is still running, wait "
    "for it to finish. If it finished successfully, the host is already "
    "installed and there is nothing to rerun. Only if it failed and the host is "
    "uninstalled should you submit a new install; if either fact is not "
    "established, do not resubmit."
)


def test_409_lock_error_refuses_attempt_bound_reattach_for_foreign_task(
    install_host_mod, tmp_path, monkeypatch, capsys, fake_client
):
    """A rejected request's fresh token cannot observe a task launched under another token."""
    state_dir = tmp_path / "bootstrap"
    state_dir.mkdir()
    bundle = _debian_v2_bundle(install_host_mod, monkeypatch, state_dir)
    custom_script_file = tmp_path / "bundle.json"
    custom_script_file.write_text(json.dumps(bundle), encoding="utf-8")

    attempt_a = "a" * 32
    attempt_b = "b" * 32
    producer_module = install_host_mod._producer_customscript_module(
        str(custom_script_file)
    )
    monkeypatch.setattr(producer_module.secrets, "token_hex", lambda _digits: attempt_b)
    # Netcup's task list has no attempt-token field. The annotation records the
    # fixture's launch provenance only; the production selection code ignores it.
    live_task = {
        "uuid": "task-launched-with-a",
        "state": "RUNNING",
        "name": "Image installation",
        "attemptToken": attempt_a,
    }
    monitor_calls = []
    observed_foreign_marker = {
        "custom_script_completed": False,
        "custom_script_completion_marker": bundle["completionMarker"],
        "custom_script_completion_error": (
            "customScript completion marker is present but does not contain "
            "this attempt's token"
        ),
    }
    lock_error = install_host_mod.HTTPStatusError(
        409,
        "Server is locked",
        json.dumps({"code": "server.lock.error"}),
    )

    run = run_install_host(
        install_host_mod,
        [
            "wizard", "--yes", "--monitor", "--image", "2",
            "--custom-script-file", str(custom_script_file),
        ],
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        capsys=capsys,
        fake_client=fake_client,
        scenario="gather",
        monitor_calls=monitor_calls,
        monitor_result=observed_foreign_marker,
        create_inputs=False,
        post_error=lock_error,
        extra_get_responses=[[live_task]],
    )

    assert f"[payload] completion attempt token={attempt_b}" in run.out
    assert run.status == 1
    assert "refusing to reattach" in run.err
    assert ATTEMPT_BOUND_409_GUIDANCE in run.err
    assert monitor_calls == []
    assert not any(
        call[0] == "get" and call[1] == "/api/v1/tasks"
        for call in run.calls
    )
    assert "customScript completion marker" not in run.err


def test_409_lock_error_reattaches_presence_only_marker(
    install_host_mod, tmp_path, monkeypatch, capsys, fake_client
):
    """A marker with no attempt identity retains the best-effort reattach."""
    marker = "/var/lib/vbpub/bootstrap/customscript_done"
    live_task = {
        "uuid": "presence-only-task",
        "state": "RUNNING",
        "name": "Image installation",
    }
    monitor_calls = []
    lock_error = install_host_mod.HTTPStatusError(
        409,
        "Server is locked",
        json.dumps({"code": "server.lock.error"}),
    )

    class PresenceOnlyClient(fake_client):
        def get(self, endpoint, params=None):
            if endpoint == "/api/v1/tasks":
                self.calls.append(("get", endpoint, params))
                return [live_task]
            return super().get(endpoint, params)

    run = run_install_host(
        install_host_mod,
        [
            "wizard", "--yes", "--monitor", "--image", "2",
            "--completion-marker", marker,
        ],
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        capsys=capsys,
        fake_client=PresenceOnlyClient,
        scenario="gather",
        monitor_calls=monitor_calls,
        post_error=lock_error,
    )

    assert run.status == 0, run.err
    assert monitor_calls[0]["task_uuid"] == "presence-only-task"
    assert monitor_calls[0]["completion_marker"] == marker
    assert monitor_calls[0]["completion_attempt_token"] is None
    assert any(
        call[0] == "get" and call[1] == "/api/v1/tasks"
        for call in run.calls
    )
    assert "Monitoring existing task instead: presence-only-task" in run.out


def test_file_driven_install_409_uses_the_shared_attempt_bound_guidance(
    install_host_mod, tmp_path, monkeypatch, capsys, fake_client
):
    state_dir = tmp_path / "bootstrap"
    state_dir.mkdir()
    bundle = _debian_v2_bundle(install_host_mod, monkeypatch, state_dir)
    config = {
        "serverId": 42,
        "hostname": "target.example",
        "imageFlavourId": 128,
        "diskName": "vda",
        "sshKeyIds": [1],
        "customScript": bundle["customScript"],
        "completionMarker": bundle["completionMarker"],
        "attemptToken": bundle["attemptToken"],
    }
    config_path = tmp_path / "target.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monitor_calls = []
    lock_error = install_host_mod.HTTPStatusError(
        409,
        "Server is locked",
        json.dumps({"code": "server.lock.error"}),
    )

    run = run_install_host(
        install_host_mod,
        [
            "install", "--config", str(config_path), "--yes",
            "--no-attach-custom-script",
        ],
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        capsys=capsys,
        fake_client=fake_client,
        scenario="file",
        monitor_calls=monitor_calls,
        post_error=lock_error,
    )

    assert run.status == 1
    assert ATTEMPT_BOUND_409_GUIDANCE in run.err
    assert "Netcup API request failed" not in run.err
    assert monitor_calls == []
    assert not any(
        call[0] == "get" and call[1] == "/api/v1/tasks"
        for call in run.calls
    )


@pytest.mark.parametrize(
    ("status", "message", "body"),
    [
        (409, "Server is locked", json.dumps({"code": "server.other.error"})),
        (400, "Bad request", json.dumps({"code": "server.lock.error"})),
    ],
    ids=["409-other-code", "400-lock-code"],
)
def test_file_driven_errors_outside_the_lock_refusal_use_the_generic_failure_message(
    install_host_mod, tmp_path, monkeypatch, capsys, fake_client,
    status, message, body,
):
    state_dir = tmp_path / "bootstrap"
    state_dir.mkdir()
    bundle = _debian_v2_bundle(install_host_mod, monkeypatch, state_dir)
    config = {
        "serverId": 42,
        "hostname": "target.example",
        "imageFlavourId": 128,
        "diskName": "vda",
        "sshKeyIds": [1],
        "customScript": bundle["customScript"],
        "completionMarker": bundle["completionMarker"],
        "attemptToken": bundle["attemptToken"],
    }
    config_path = tmp_path / "target.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monitor_calls = []
    error = install_host_mod.HTTPStatusError(status, message, body)

    run = run_install_host(
        install_host_mod,
        [
            "install", "--config", str(config_path), "--yes",
            "--no-attach-custom-script",
        ],
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        capsys=capsys,
        fake_client=fake_client,
        scenario="file",
        monitor_calls=monitor_calls,
        post_error=error,
    )

    assert run.status == 1
    assert install_host_mod._http_failure_message(error) in run.err
    assert ATTEMPT_BOUND_409_GUIDANCE not in run.err
    assert monitor_calls == []
    assert not any(
        call[0] == "get" and call[1] == "/api/v1/tasks"
        for call in run.calls
    )


def test_readme_attempt_token_example_passes_the_consumer_validator(install_host_mod):
    readme = Path(__file__).resolve().parents[1] / "README.md"
    text = readme.read_text(encoding="utf-8")
    sample = re.search(r'"attemptToken": "([^"]+)"', text)
    assert sample is not None
    assert (
        install_host_mod._validate_completion_attempt_token(sample.group(1))
        == sample.group(1)
    )
    assert "presence-only, omit `attemptToken`" in text


# --- payload validation ---------------------------------------------------

def test_validate_payload_allows_missing_image_and_ssh_keys(install_host_mod):
    errors = install_host_mod._validate_installation_payload({"serverId": 1, "diskName": "vda"})
    assert errors == []


def test_validate_payload_rejects_bad_types(install_host_mod):
    errors = install_host_mod._validate_installation_payload(
        {"serverId": "not-an-int", "diskName": 5, "imageFlavourId": "x"}
    )
    joined = " ".join(errors)
    assert "serverId" in joined and "diskName" in joined and "imageFlavourId" in joined


def test_validate_payload_requires_server_or_hostname(install_host_mod):
    errors = install_host_mod._validate_installation_payload({"diskName": "vda"})
    assert any("serverId" in e or "hostname" in e for e in errors)


# --- settings loader (no defaults in Python; unused keys are errors too) --

def test_load_settings_happy_path(install_host_mod, tmp_path):
    toml_path = tmp_path / "s.toml"
    toml_path.write_text('[a]\nb = 1\nc = "x"\n')
    result = install_host_mod._load_settings(toml_path, {"a.b", "a.c"})
    assert result == {"a.b": 1, "a.c": "x"}


def test_load_settings_missing_key_errors(install_host_mod, tmp_path):
    toml_path = tmp_path / "s.toml"
    toml_path.write_text("[a]\nb = 1\n")
    with pytest.raises(SystemExit, match="missing required settings"):
        install_host_mod._load_settings(toml_path, {"a.b", "a.c"})


def test_load_settings_unknown_key_errors(install_host_mod, tmp_path):
    toml_path = tmp_path / "s.toml"
    toml_path.write_text("[a]\nb = 1\nextra = 2\n")
    with pytest.raises(SystemExit, match="unknown/unexpected settings"):
        install_host_mod._load_settings(toml_path, {"a.b"})


def test_real_settings_file_is_valid(install_host_mod):
    """The committed install-host.toml must itself satisfy the schema."""
    settings = install_host_mod._load_runtime_settings()
    assert settings["ssh.user"] == "root"
    assert settings["ssh.controller_fqdn"] == "automatic"
    assert settings["ssh.completion_wait_seconds"] == 1800.0


# --- local identity key auto-generation -----------------------------------

def test_ensure_local_identity_refuses_placeholder_fqdn(install_host_mod, tmp_path):
    key_path = tmp_path / "key"
    with pytest.raises(CliFailure, match="placeholder"):
        install_host_mod._ensure_local_identity_file_exists(str(key_path), "CHANGE-ME.example.invalid")
    assert not key_path.exists()


def test_ensure_local_identity_generates_key_when_missing(install_host_mod, tmp_path):
    key_path = tmp_path / "subdir" / "key"
    install_host_mod._ensure_local_identity_file_exists(str(key_path), "controller.example.com")
    assert key_path.exists()
    pub = key_path.with_suffix(".pub")
    assert pub.exists()
    comment = pub.read_text()
    assert "vbpub-controller-ephemeral" in comment
    assert "key@controller.example.com" in comment


def test_controller_identity_reuses_existing_dated_host_key(install_host_mod, tmp_path, monkeypatch):
    _fix_datetime_to(install_host_mod, monkeypatch, 2026, 9, 21)
    existing = tmp_path / "vbpub-scp_installer-r1002.vxxu.de-20260901-ed25519"
    _write_fake_identity_at(existing)
    template = str(tmp_path / "vbpub-scp_installer-{host}-{date}-ed25519")

    resolved = install_host_mod._resolve_or_create_controller_identity(
        template,
        "r1002.vxxu.de",
        explicit=False,
        controller_fqdn="controller.example.com",
    )
    assert resolved == str(existing)
    assert not (tmp_path / "vbpub-scp_installer-r1002.vxxu.de-20260921-ed25519").exists()


def test_controller_identity_rejects_stale_public_key_pair(install_host_mod, tmp_path):
    private = tmp_path / "controller-key"
    private.write_text("not-a-private-key\n")
    private.with_suffix(".pub").write_text("ssh-ed25519 AAAA-stale comment\n")
    assert not install_host_mod._identity_is_reusable(private)
    with pytest.raises(CliFailure, match="does not exist|not a readable private key"):
        install_host_mod._validate_existing_identity(str(private))


def test_resolve_controller_fqdn_passes_through_explicit_value(install_host_mod):
    assert install_host_mod._resolve_controller_fqdn("controller.example.com") == "controller.example.com"


def test_resolve_controller_fqdn_automatic_prefers_reverse_dns_of_public_ip(install_host_mod, monkeypatch):
    monkeypatch.setattr(install_host_mod, "_detect_public_ip", lambda: "203.0.113.45")
    monkeypatch.setattr(install_host_mod, "_reverse_dns", lambda ip: "controller.example.net")
    assert install_host_mod._resolve_controller_fqdn("automatic") == "controller.example.net"


def test_resolve_controller_fqdn_automatic_falls_back_to_bare_ip_without_ptr(install_host_mod, monkeypatch):
    monkeypatch.setattr(install_host_mod, "_detect_public_ip", lambda: "203.0.113.45")
    monkeypatch.setattr(install_host_mod, "_reverse_dns", lambda ip: None)
    assert install_host_mod._resolve_controller_fqdn("automatic") == "203.0.113.45"


def test_resolve_controller_fqdn_automatic_falls_back_to_local_hostname_offline(install_host_mod, monkeypatch):
    monkeypatch.setattr(install_host_mod, "_detect_public_ip", lambda: None)
    monkeypatch.setattr(install_host_mod.socket, "getfqdn", lambda: "my-devcontainer")
    assert install_host_mod._resolve_controller_fqdn("automatic") == "my-devcontainer"


def test_ensure_local_identity_automatic_uses_reverse_dns(install_host_mod, tmp_path, monkeypatch):
    monkeypatch.setattr(install_host_mod, "_detect_public_ip", lambda: "203.0.113.45")
    monkeypatch.setattr(install_host_mod, "_reverse_dns", lambda ip: "controller.example.net")
    key_path = tmp_path / "key"
    install_host_mod._ensure_local_identity_file_exists(str(key_path), "automatic")
    pub = key_path.with_suffix(".pub")
    comment = pub.read_text()
    assert "vbpub-controller-ephemeral" in comment
    assert "key@controller.example.net" in comment


def test_ensure_local_identity_automatic_refuses_when_everything_fails(install_host_mod, tmp_path, monkeypatch):
    monkeypatch.setattr(install_host_mod, "_detect_public_ip", lambda: None)
    monkeypatch.setattr(install_host_mod.socket, "getfqdn", lambda: "")
    key_path = tmp_path / "key"
    with pytest.raises(CliFailure, match="placeholder"):
        install_host_mod._ensure_local_identity_file_exists(str(key_path), "automatic")
    assert not key_path.exists()


def test_detect_public_ip_returns_none_on_network_error(install_host_mod, monkeypatch):
    def fail(*a, **k):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(install_host_mod.urllib.request, "urlopen", fail)
    assert install_host_mod._detect_public_ip() is None


def test_detect_public_ip_parses_plain_ip_body(install_host_mod, monkeypatch):
    monkeypatch.setattr(
        install_host_mod.urllib.request, "urlopen", lambda req, timeout=5.0: FakeHTTPResponse(b"203.0.113.45\n")
    )
    assert install_host_mod._detect_public_ip() == "203.0.113.45"


def test_reverse_dns_returns_none_when_lookup_fails(install_host_mod, monkeypatch):
    def fail(ip):
        raise OSError("no PTR record")

    monkeypatch.setattr(install_host_mod.socket, "gethostbyaddr", fail)
    assert install_host_mod._reverse_dns("203.0.113.45") is None


def test_ensure_local_identity_noop_when_exists(install_host_mod, tmp_path, monkeypatch):
    key_path = tmp_path / "key"
    key_path.write_text("existing")

    def fail(*a, **k):
        raise AssertionError("should not call ssh-keygen when the key already exists")

    monkeypatch.setattr(install_host_mod.subprocess, "run", fail)
    install_host_mod._ensure_local_identity_file_exists(str(key_path), "controller.example.com")


# --- interactive fill-in helpers ------------------------------------------

def test_resolve_image_flavour_uses_preselected(install_host_mod, fake_client):
    client = fake_client(allow=())
    result = install_host_mod._resolve_image_flavour(client, 1, {"id": 99, "name": "preset"}, interactive=False)
    assert result == {"id": 99, "name": "preset"}


def test_resolve_image_flavour_requires_a_selection_noninteractive(install_host_mod, fake_client):
    flavours = [
        {"id": 1, "image": {"name": "Debian 12.0 UEFI amd64"}},
        {"id": 2, "image": {"name": "Debian 13.2 UEFI amd64"}},
        {"id": 3, "image": {"name": "Ubuntu 24.04 UEFI amd64"}},
    ]
    client = fake_client(get_responses=[flavours])
    with pytest.raises(CliFailure, match="--image"):
        install_host_mod._resolve_image_flavour(client, 1, None, interactive=False)


def test_wizard_yes_refuses_implicit_image_before_api_work(
    install_host_mod, monkeypatch
):
    monkeypatch.setattr(
        install_host_mod,
        "_build_authenticated_client",
        lambda: pytest.fail("image selection refusal must precede authentication"),
    )
    args = types.SimpleNamespace(command="wizard", yes=True, image=None)
    with pytest.raises(CliFailure, match="wizard --yes requires an explicit --image"):
        install_host_mod._run_install_workflow_body(args, None)


def test_resolve_image_flavour_uses_explicit_newest_selection(install_host_mod, fake_client):
    flavours = [
        {"id": 1, "image": {"name": "Debian 12.0 UEFI amd64"}},
        {"id": 2, "image": {"name": "Debian 13.2 UEFI amd64"}},
    ]
    client = fake_client(get_responses=[flavours])
    result = install_host_mod._resolve_image_flavour(
        client, 1, None, interactive=False, selection="newest"
    )
    assert result["id"] == 2  # newest Debian


def test_resolve_image_flavour_uses_explicit_id_and_refuses_unavailable_id(install_host_mod, fake_client):
    flavours = [
        {"id": 128, "image": {"name": "Debian 13.2 UEFI amd64"}},
        {"id": 129, "image": {"name": "Ubuntu 24.04 UEFI amd64"}},
    ]
    client = fake_client(get_responses=[flavours])
    assert install_host_mod._resolve_image_flavour(
        client, 1, None, interactive=False, selection="128"
    ) == {"id": 128, "name": "Debian 13.2 UEFI amd64"}
    client = fake_client(get_responses=[flavours])
    with pytest.raises(CliFailure, match="not an available Debian UEFI image"):
        install_host_mod._resolve_image_flavour(
            client, 1, None, interactive=False, selection="129"
        )


def test_resolve_image_flavour_interactive_prompts(install_host_mod, fake_client, monkeypatch):
    flavours = [
        {"id": 1, "image": {"name": "Debian 12.0 UEFI amd64"}},
        {"id": 2, "image": {"name": "Debian 13.2 UEFI amd64"}},
    ]
    client = fake_client(get_responses=[flavours])
    monkeypatch.setattr("builtins.input", lambda prompt="": "2")  # 2nd listed = older (sorted newest-first)
    result = install_host_mod._resolve_image_flavour(client, 1, None, interactive=True)
    assert result["id"] == 1


def test_wizard_output_path_is_per_host_under_runtime_dir(install_host_mod, tmp_path):
    default = install_host_mod._wizard_output_path(None, "v1001.vxxu.de")
    assert default == install_host_mod.DEFAULT_RUNTIME_DIR / "target-host.v1001.vxxu.de.jsonc"
    assert default.is_relative_to(install_host_mod.NETCUP_DIR)
    assert "artifacts" in default.parts
    assert install_host_mod._wizard_output_path(None, "r1002.vxxu.de") != default

    explicit = install_host_mod._wizard_output_path(tmp_path, "r1002.vxxu.de")
    assert explicit == tmp_path / "target-host.r1002.vxxu.de.jsonc"
    assert install_host_mod._wizard_output_path(tmp_path, "odd/host name") == (
        tmp_path / "target-host.odd-host-name.jsonc"
    )
    with pytest.raises(CliFailure, match="worktree root"):
        install_host_mod._wizard_output_path(install_host_mod.WORKTREE_ROOT, "v1001.vxxu.de")


def test_explicit_wizard_config_output_cannot_write_into_worktree(install_host_mod, tmp_path):
    with pytest.raises(CliFailure, match="outside the worktree"):
        install_host_mod._validate_wizard_config_output_path(
            install_host_mod.WORKTREE_ROOT / "scripts/netcup/target-host.v1001.jsonc"
        )
    external = tmp_path / "target-host.v1001.jsonc"
    assert install_host_mod._validate_wizard_config_output_path(external) == external


def test_per_host_wizard_payload_name_is_gitignored(install_host_mod):
    result = subprocess.run(
        ["git", "check-ignore", "-q", "target-host.v1001.vxxu.de.jsonc"],
        cwd=install_host_mod.NETCUP_DIR,
        check=False,
    )
    assert result.returncode == 0


def test_debian_v2_bundle_rejects_stale_config_before_any_api_work(
    install_host_mod, monkeypatch, tmp_path
):
    stale_config = {
        "schema_version": 1,
        "root_max_size_gb": 40,
        "root_resize_policy": "grow",
        "disk_layout": "dev-host",
    }
    bundle = tmp_path / "stale-bundle.json"
    bundle.write_text(
        json.dumps({
            "config": stale_config,
            "customScript": _v2_script(stale_config),
            "completionMarker": "/var/lib/vbpub/bootstrap/stage1_done",
        }),
        encoding="utf-8",
    )

    def no_api_calls():
        raise AssertionError("stale bundle must be refused before Netcup API work")

    monkeypatch.setattr(install_host_mod, "_build_authenticated_client", no_api_calls)
    assert install_host_mod.main([
        "wizard", "--dry-run", "--yes", "--image", "128",
        "--server-id", "804027", "--custom-script-file", str(bundle),
    ]) == 2


def test_debian_v2_bundle_rejects_disagreeing_embedded_and_script_configs(
    install_host_mod, tmp_path
):
    valid = {"schema_version": 1, "fresh_install": True}
    stale = {"schema_version": 1, "fresh_install": True, "root_resize_policy": "grow"}
    bundle = tmp_path / "mismatch.json"
    bundle.write_text(json.dumps({
        "config": valid,
        "customScript": _v2_script(stale),
        "completionMarker": "/var/lib/vbpub/bootstrap/stage1_done",
    }), encoding="utf-8")
    with pytest.raises(CliFailure, match="strict v2 config validation"):
        install_host_mod._load_custom_script_file(str(bundle))


def test_resolve_ssh_key_ids_uses_preselected(install_host_mod, fake_client):
    client = fake_client(allow=())
    assert install_host_mod._resolve_ssh_key_ids(client, 1, [42], None, interactive=False) == [42]


def test_resolve_ssh_key_ids_auto_selects_all_noninteractive(install_host_mod, fake_client):
    keys = [{"id": 10, "name": "a"}, {"id": 20, "name": "b"}]
    client = fake_client(get_responses=[keys])
    assert install_host_mod._resolve_ssh_key_ids(client, 1, None, None, interactive=False) == [10, 20]


def test_resolve_ssh_key_ids_selects_existing_account_key_without_creation(
    install_host_mod, fake_client, monkeypatch
):
    keys = [{"id": 10, "name": "persistent"}, {"id": 20, "name": "backup"}]
    client = fake_client(get_responses=[keys])
    monkeypatch.setattr("builtins.input", lambda prompt="": "2")

    assert install_host_mod._resolve_ssh_key_ids(
        client, 1, None, "/tmp/controller-key", interactive=True
    ) == [20]
    assert not any(call[0] == "post" for call in client.calls)


def test_resolve_ssh_key_ids_can_select_no_persistent_account_key(
    install_host_mod, fake_client, monkeypatch
):
    keys = [{"id": 10, "name": "persistent"}]
    client = fake_client(get_responses=[keys])
    monkeypatch.setattr("builtins.input", lambda prompt="": "none")

    assert install_host_mod._resolve_ssh_key_ids(
        client, 1, None, "/tmp/controller-key", interactive=True
    ) is None
    assert not any(call[0] == "post" for call in client.calls)


def test_resolve_ssh_key_ids_none_when_no_keys(install_host_mod, fake_client):
    client = fake_client(get_responses=[[]])
    assert install_host_mod._resolve_ssh_key_ids(client, 1, None, None, interactive=False) is None


# --- HTTP client (mocked urllib) ------------------------------------------

def test_get_access_token_happy_path(install_host_mod, monkeypatch):
    body = json.dumps({"access_token": "tok123", "expires_in": 300}).encode()
    monkeypatch.setattr(install_host_mod.urllib.request, "urlopen", lambda req, timeout=30: FakeHTTPResponse(body))
    assert install_host_mod.get_access_token("refresh") == "tok123"


def test_get_access_token_rejects_non_object_json(install_host_mod, monkeypatch):
    monkeypatch.setattr(
        install_host_mod.urllib.request,
        "urlopen",
        lambda req, timeout=30: FakeHTTPResponse(b"[]"),
    )
    with pytest.raises(RuntimeError, match="JSON object"):
        install_host_mod.get_access_token("refresh")


def test_presigned_upload_streams_without_api_authorization(install_host_mod, monkeypatch, tmp_path):
    class Response:
        status = 200

        def read(self, limit):
            return b""

        def getheaders(self):
            return [("ETag", '"etag-1"')]

    class Connection:
        instances = []

        def __init__(self, *args, **kwargs):
            self.headers = []
            self.sent = []
            self.__class__.instances.append(self)

        def putrequest(self, method, target):
            self.request = (method, target)

        def putheader(self, key, value):
            self.headers.append((key, value))

        def endheaders(self):
            pass

        def send(self, chunk):
            self.sent.append(chunk)

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(install_host_mod.netcup_scp_client.http.client, "HTTPConnection", Connection)
    path = tmp_path / "custom.iso"
    path.write_bytes(b"abc")
    headers = install_host_mod.netcup_scp_client.upload_file_to_presigned_url(
        "http://object.invalid/upload?signature=secret", path
    )
    connection = Connection.instances[0]
    assert connection.request == ("PUT", "/upload?signature=secret")
    assert ("Authorization", "Bearer") not in connection.headers
    assert b"".join(connection.sent) == b"abc"
    assert headers["etag"] == '"etag-1"'


def test_client_get_retries_after_401(install_host_mod, monkeypatch):
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.HTTPError(req.full_url, 401, "unauthorized", None, io.BytesIO(b"{}"))
        return FakeHTTPResponse(json.dumps({"ok": True}).encode())

    monkeypatch.setattr(install_host_mod.urllib.request, "urlopen", fake_urlopen)
    # NetcupSCPClient.refresh_access_token() calls get_access_token() as a
    # name resolved in netcup_scp_client's OWN globals (that's where the
    # client class is defined), not install_host_mod's -- patching the
    # latter would silently not affect the client's internal retry call.
    monkeypatch.setattr(install_host_mod.netcup_scp_client, "get_access_token", lambda rt: "new-token")
    client = install_host_mod.NetcupSCPClient("old-token", refresh_token="rt")
    result = client.get("/api/v1/tasks/x")
    assert result == {"ok": True}
    assert calls["n"] == 2


def test_client_post_without_body_sets_json_content_type(install_host_mod, monkeypatch):
    requests = []

    def fake_urlopen(req, timeout=30):
        requests.append(req)
        return FakeHTTPResponse(b"{}")

    monkeypatch.setattr(install_host_mod.urllib.request, "urlopen", fake_urlopen)
    client = install_host_mod.NetcupSCPClient("test-access-token")
    assert client.post("/api/v1/users/1/isos/restore.iso?multipart=true") == {}
    assert requests[0].get_header("Content-type") == "application/json"
    assert requests[0].data is None


def test_client_bodyless_post_retry_after_401_keeps_content_type_and_new_token(install_host_mod, monkeypatch):
    """NC-01: the retried bodyless POST must still be JSON-typed, bodyless, and re-authenticated."""
    requests = []

    def fake_urlopen(req, timeout=30):
        requests.append(req)
        if len(requests) == 1:
            raise urllib.error.HTTPError(req.full_url, 401, "unauthorized", None, io.BytesIO(b"{}"))
        return FakeHTTPResponse(b"{}")

    monkeypatch.setattr(install_host_mod.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(install_host_mod.netcup_scp_client, "get_access_token", lambda rt: "new-token")
    client = install_host_mod.NetcupSCPClient("old-token", refresh_token="rt")
    assert client.post("/api/v1/users/1/isos/restore.iso?multipart=true") == {}
    assert len(requests) == 2
    assert requests[0].get_header("Authorization") == "Bearer old-token"
    assert requests[1].get_header("Authorization") == "Bearer new-token"
    assert requests[1].get_header("Content-type") == "application/json"
    assert requests[1].data is None


def test_client_post_401_without_refresh_token_raises_without_retry(install_host_mod, monkeypatch):
    """NC-01: with no refresh token a 401 is final: one request, the HTTP error surfaces."""
    requests = []

    def fake_urlopen(req, timeout=30):
        requests.append(req)
        raise urllib.error.HTTPError(req.full_url, 401, "unauthorized", None, io.BytesIO(b"{}"))

    monkeypatch.setattr(install_host_mod.urllib.request, "urlopen", fake_urlopen)
    client = install_host_mod.NetcupSCPClient("old-token")
    with pytest.raises(install_host_mod.netcup_scp_client.HTTPStatusError):
        client.post("/api/v1/users/1/isos/restore.iso?multipart=true")
    assert len(requests) == 1


# --- install_from_payload: --dry-run must never mutate -------------------

def test_install_from_payload_dry_run_never_posts(install_host_mod, tmp_path, fake_client, capsys):
    payload = {
        "serverId": 12345,
        "hostname": "test.example.com",
        "imageFlavourId": 128,
        "diskName": "vda",
        "sshKeyIds": [1],
        "customScript": "echo hi",
    }
    payload_path = tmp_path / "target-host.jsonc"
    payload_path.write_text(json.dumps(payload))

    client = fake_client(allow=("get", "get_user_info"))  # post/patch NOT allowed
    args = types.SimpleNamespace(dry_run=True, yes=True, ssh_identity_file=None)

    install_host_mod.install_from_payload(client, str(payload_path), args)

    assert not any(c[0] == "post" for c in client.calls)
    out = capsys.readouterr().out
    assert "dry-run" in out.lower()


def test_install_from_payload_refuses_protected_server_before_account_key_work(
    install_host_mod, tmp_path, fake_client, monkeypatch, capsys
):
    payload = {
        "serverId": 12345,
        "hostname": "test.example.com",
        "imageFlavourId": 128,
        "diskName": "vda",
        "sshKeyIds": [1],
        "customScript": "echo hi",
    }
    payload_path = tmp_path / "target-host.jsonc"
    payload_path.write_text(json.dumps(payload))
    monkeypatch.setenv("NETCUP_PROTECTED_SERVERS", "v2202503209318326780")
    client = fake_client(
        get_responses=[{"id": 12345, "name": "v2202503209318326780"}],
        allow=("get",),
    )
    args = types.SimpleNamespace(dry_run=False, yes=True, ssh_identity_file=None)

    with pytest.raises(CliFailure, match="protected") as exc:
        install_host_mod.install_from_payload(client, str(payload_path), args)
    assert exc.value.exit_code == 2
    assert [call for call in client.calls if call[0] == "post"] == []


def test_install_from_payload_cli_ssh_key_ids_override_payload(
    install_host_mod, tmp_path, fake_client, capsys
):
    payload = {
        "serverId": 12345,
        "hostname": "test.example.com",
        "imageFlavourId": 128,
        "diskName": "vda",
        "sshKeyIds": [1],
        "customScript": "echo hi",
    }
    payload_path = tmp_path / "target-host.jsonc"
    payload_path.write_text(json.dumps(payload))

    client = fake_client(allow=("get",))
    args = types.SimpleNamespace(
        dry_run=True,
        yes=True,
        ssh_identity_file=None,
        ssh_key_ids=[42, 43],
    )

    install_host_mod.install_from_payload(client, str(payload_path), args)

    output = capsys.readouterr().out
    assert '"sshKeyIds": [' in output
    assert "    42," in output
    assert "    43" in output


def test_install_from_payload_rejects_invalid_payload(install_host_mod, tmp_path, fake_client):
    payload_path = tmp_path / "bad.jsonc"
    payload_path.write_text(json.dumps({"imageFlavourId": "not-an-int"}))
    client = fake_client(allow=())
    args = types.SimpleNamespace(dry_run=True, yes=True, ssh_identity_file=None)

    with pytest.raises(CliFailure, match="preflight validation"):
        install_host_mod.install_from_payload(client, str(payload_path), args)


def test_install_from_payload_missing_file_exits_cleanly(install_host_mod, tmp_path, fake_client, capsys):
    """A missing config is a concise domain failure, never a traceback."""
    missing_path = tmp_path / "does-not-exist.jsonc"
    client = fake_client(allow=())
    args = types.SimpleNamespace(dry_run=True, yes=True, ssh_identity_file=None)

    with pytest.raises(CliFailure, match="config file not found") as exc_info:
        install_host_mod.install_from_payload(client, str(missing_path), args)

    assert exc_info.value.exit_code == 2
    assert str(missing_path) in exc_info.value.message


def test_install_confirmation_ctrl_c_is_a_clean_cancel(
    install_host_mod, tmp_path, fake_client, monkeypatch, capsys
):
    def cancel(_args, _runtime):
        raise KeyboardInterrupt

    monkeypatch.setattr(install_host_mod, "_prepare_runtime_arguments", lambda args, _runtime: args)
    monkeypatch.setattr(install_host_mod, "_run_install_workflow_body", cancel)

    assert install_host_mod.main(["wizard"]) == 130
    output = capsys.readouterr()
    assert "Cancelled." in output.err
    assert "Traceback" not in output.out
    assert "Traceback" not in output.err


# --- main() interactive-gather path: --dry-run must never touch disk -----
#
# Regression coverage for a real bug found 2026-09-08 live-testing against a
# real netcup host: step 8 (save_payload_with_comments, unconditional) ran
# BEFORE the dry-run early-return, so `--dry-run` (no --payload) silently
# overwrote an existing target-host.jsonc, and could even bake in the
# dry-run-only "-1" placeholder sshKeyId sentinel (from
# _ensure_netcup_ssh_key_id_for_identity's dry_run branch) as if it were a
# real, install-ready id. Fixed by moving the dry-run check before the save.

def _write_fake_identity(tmp_path):
    identity = tmp_path / "id_ed25519"
    subprocess.run(
        ["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(identity), "-C", "test@fake"],
        check=True,
        capture_output=True,
        text=True,
    )
    return identity


def _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args):
    if not hasattr(args, "command"):
        args.command = "wizard"
    args.verb = args.command
    monkeypatch.setattr(
        install_host_mod, "DEFAULT_RUNTIME_DIR", Path.cwd() / "artifacts" / "install-host"
    )
    monkeypatch.setattr(install_host_mod, "SERVER_NAME", "test-server")
    monkeypatch.setattr(install_host_mod, "get_access_token", lambda rt: "fake-token")
    monkeypatch.setattr(install_host_mod, "NetcupSCPClient", lambda *a, **kw: client)
    monkeypatch.setenv("NETCUP_SCP_API_REFRESH_TOKEN", "fake-refresh-token")
    monkeypatch.setenv("NETCUP_SCP_API_SERVER_NAME", "test-server")
    runtime = CliRuntime(
        identity=install_host_mod.IDENTITY,
        output=CliOutput(install_host_mod.IDENTITY),
        yes=bool(getattr(args, "yes", False)),
        dry_run=bool(vars(args).get("dry_run", False)),
    )

    def run(**_kwargs):
        return install_host_mod._run_install_workflow(args, runtime)

    monkeypatch.setattr(
        install_host_mod,
        "build_cli",
        lambda: types.SimpleNamespace(run=run),
    )


def _fake_gather_client(fake_client, *, user_id=7):
    servers = [{"id": 42}]
    server_details = {
        "serverLiveInfo": {"disks": [{"dev": "vda", "capacityInMiB": 524288}]},
        "hostname": "target.example",
    }
    flavours = [{"id": 2, "image": {"name": "Debian 13.2 UEFI amd64"}}]
    ssh_keys: list = []  # empty account: no match -> forces the dry-run "-1" sentinel path
    return fake_client(
        get_responses=[servers, server_details, flavours, ssh_keys, ssh_keys],
        user_info={"id": user_id},
        allow=("get", "get_user_info"),
    )


def test_main_interactive_dry_run_preserves_existing_target_host_jsonc(
    install_host_mod, tmp_path, fake_client, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    existing = tmp_path / "target-host.jsonc"
    existing_content = '{\n  "serverId": 1,\n  "hostname": "keep-me.example"\n}\n'
    existing.write_text(existing_content)

    identity_file = _write_fake_identity(tmp_path)
    client = _fake_gather_client(fake_client)
    args = types.SimpleNamespace(
        attach_only=False, payload=None, poweroff=False, dry_run=True, yes=True,
        image="2", ssh_identity_file=str(identity_file),
    )
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)

    install_host_mod.main()

    assert existing.read_text() == existing_content, "dry-run must not touch an existing target-host.jsonc"
    assert not any(c[0] == "post" for c in client.calls)
    out = capsys.readouterr().out
    assert "target-host.target.example.jsonc" in out


def test_main_interactive_dry_run_does_not_create_target_host_jsonc(
    install_host_mod, tmp_path, fake_client, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    assert not (tmp_path / "target-host.jsonc").exists()

    identity_file = _write_fake_identity(tmp_path)
    client = _fake_gather_client(fake_client)
    args = types.SimpleNamespace(
        attach_only=False, payload=None, poweroff=False, dry_run=True, yes=True,
        image="2", ssh_identity_file=str(identity_file),
    )
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)

    install_host_mod.main()

    assert not (tmp_path / "target-host.jsonc").exists(), "dry-run must not create target-host.jsonc"


def test_main_wizard_uses_built_in_defaults_and_can_omit_bootstrap(
    install_host_mod, tmp_path, fake_client, monkeypatch, capsys
):
    """The wizard no longer reads a hidden server-dependent recipe, and its
    Debian v2 customScript is an explicit optional choice."""
    monkeypatch.chdir(tmp_path)

    identity_file = _write_fake_identity(tmp_path)
    client = _fake_gather_client(fake_client)
    args = types.SimpleNamespace(
        command="wizard", attach_only=False, payload=None, config_path=None,
        poweroff=False, dry_run=True, yes=True, debian_install_v2=False,
        image="2", ssh_identity_file=str(identity_file),
    )
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)

    install_host_mod.main()

    out = capsys.readouterr().out
    summary = out.split("INSTALLATION PARAMETERS SUMMARY")[1]
    json_text = summary.split("{", 1)[1].rsplit("}", 1)[0]
    payload = json.loads("{" + json_text + "}")
    assert payload["imageFlavourId"] == 2
    assert payload["locale"] == install_host_mod.INSTALLATION_CONFIG["locale"]
    assert "customScript" not in payload


def _fix_datetime_to(install_host_mod, monkeypatch, year, month, day):
    class _FixedDatetime(install_host_mod.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(year, month, day)

    monkeypatch.setattr(install_host_mod, "datetime", _FixedDatetime)


def _write_fake_identity_at(path):
    subprocess.run(
        ["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(path), "-C", "test@fake"],
        check=True,
        capture_output=True,
        text=True,
    )


def test_main_interactive_uses_live_hostname_for_identity_label_not_raw_server_name(
    install_host_mod, tmp_path, fake_client, monkeypatch, capsys
):
    """SERVER_NAME holds netcup's own opaque internal server name (e.g.
    "v2202511209318406253"), not a human label -- the SSH identity file must
    be labeled from the live-resolved "hostname" field instead (operator
    ask, 2026-09-08), reusing the SAME /api/v1/servers lookup for step 1
    rather than fetching it a second time."""
    monkeypatch.chdir(tmp_path)
    _fix_datetime_to(install_host_mod, monkeypatch, 2026, 9, 8)

    expected_identity = tmp_path / "vbpub-scp_installer-v1001.vxxu.de-20260908-ed25519"
    _write_fake_identity_at(expected_identity)
    custom_script_file = tmp_path / "customscript.json"
    custom_script_file.write_text(
        json.dumps({"customScript": "CONTROLLER_SSH_PUBKEY='{{CONTROLLER_SSH_PUBKEY}}' python3 -"})
    )

    servers = [{"id": 804027, "hostname": "v1001.vxxu.de"}]
    server_details = {
        "serverLiveInfo": {"disks": [{"dev": "vda", "capacityInMiB": 524288}]},
        "hostname": "v1001.vxxu.de",
    }
    flavours = [{"id": 2, "image": {"name": "Debian 13.2 UEFI amd64"}}]
    ssh_keys: list = []
    client = fake_client(
        get_responses=[servers, server_details, flavours, ssh_keys, ssh_keys],
        user_info={"id": 7},
        allow=("get", "get_user_info"),
    )
    identity_template = str(tmp_path / "vbpub-scp_installer-{host}-{date}-ed25519")
    args = types.SimpleNamespace(
        attach_only=False, payload=None, poweroff=False, dry_run=True, yes=True,
        image="2", ssh_identity_file=identity_template, custom_script_file=str(custom_script_file),
    )
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)

    install_host_mod.main()

    assert args.ssh_identity_file == str(expected_identity)
    server_gets = [c for c in client.calls if c[0] == "get" and c[1] == "/api/v1/servers"]
    assert len(server_gets) == 1, "must reuse the labeling lookup for step 1, not fetch it twice"


def test_main_interactive_falls_back_to_server_name_when_no_live_hostname(
    install_host_mod, tmp_path, fake_client, monkeypatch, capsys
):
    """The identity label uses the validated server details hostname."""
    monkeypatch.chdir(tmp_path)
    _fix_datetime_to(install_host_mod, monkeypatch, 2026, 9, 8)

    expected_identity = tmp_path / "vbpub-scp_installer-target.example-20260908-ed25519"
    _write_fake_identity_at(expected_identity)
    custom_script_file = tmp_path / "customscript.txt"
    custom_script_file.write_text("CONTROLLER_SSH_PUBKEY='{{CONTROLLER_SSH_PUBKEY}}' python3 -\n")

    client = _fake_gather_client(fake_client)  # servers = [{"id": 42}], no "hostname"
    client._get_responses[0] = [{"id": 804027}]
    identity_template = str(tmp_path / "vbpub-scp_installer-{host}-{date}-ed25519")
    args = types.SimpleNamespace(
        attach_only=False, payload=None, poweroff=False, dry_run=True, yes=True,
        image="2", ssh_identity_file=identity_template, custom_script_file=str(custom_script_file),
    )
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)

    install_host_mod.main()

    assert args.ssh_identity_file == str(expected_identity)


def test_main_interactive_recovers_from_labeling_lookup_failure(
    install_host_mod, tmp_path, monkeypatch, capsys
):
    """Target lookup failure is reported before any identity side effect."""
    monkeypatch.chdir(tmp_path)
    _fix_datetime_to(install_host_mod, monkeypatch, 2026, 9, 8)

    class _AlwaysRaisingClient:
        def __init__(self):
            self.calls = []

        def get(self, endpoint, params=None):
            self.calls.append(("get", endpoint, params))
            raise install_host_mod.HTTPStatusError(503, "Service Unavailable", "")

    client = _AlwaysRaisingClient()
    identity_template = str(tmp_path / "vbpub-scp_installer-{host}-{date}-ed25519")
    args = types.SimpleNamespace(
        attach_only=False, payload=None, poweroff=False, dry_run=True, yes=True,
        image="2", ssh_identity_file=identity_template,
    )
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)
    monkeypatch.setattr(install_host_mod, "get_access_token", lambda rt: "fake-token")
    monkeypatch.setattr(install_host_mod, "NetcupSCPClient", lambda *a, **kw: client)

    with pytest.raises(CliFailure, match="target lookup failed") as exc_info:
        install_host_mod.main()

    assert exc_info.value.exit_code == 1
    # Authentication/target resolution failed before identity discovery or
    # generation, and the API was called only once.
    assert not list(tmp_path.glob("vbpub-scp_installer-*-20260908-ed25519"))
    assert len(client.calls) == 1


def test_main_payload_mode_uses_payload_hostname_for_identity_label(
    install_host_mod, tmp_path, fake_client, monkeypatch, capsys
):
    """--payload mode must label the SSH identity file from the payload's
    OWN "hostname" field via a purely local peek (no API call needed just
    to name the file) -- SERVER_NAME is often unset entirely in this mode."""
    monkeypatch.chdir(tmp_path)
    _fix_datetime_to(install_host_mod, monkeypatch, 2026, 9, 8)

    expected_identity = tmp_path / "vbpub-scp_installer-r1002.vxxu.de-20260908-ed25519"
    _write_fake_identity_at(expected_identity)

    payload_path = tmp_path / "target-host-r1002.jsonc"
    payload_path.write_text(
        '{\n'
        '  "serverId": 799611,\n'
        '  "hostname": "r1002.vxxu.de",\n'
        '  "diskName": "vda",\n'
        '  "imageFlavourId": 128,\n'
        "  \"customScript\": \"CONTROLLER_SSH_PUBKEY='{{CONTROLLER_SSH_PUBKEY}}' python3 -\",\n"
        '  "sshKeyIds": [22556]\n'
        '}\n'
    )

    client = fake_client(get_responses=[{"serverLiveInfo": {}}], allow=("get",))
    identity_template = str(tmp_path / "vbpub-scp_installer-{host}-{date}-ed25519")
    args = types.SimpleNamespace(
        command="install", attach_only=False, payload=None, config_path=str(payload_path),
        poweroff=False, dry_run=True, yes=True,
        ssh_identity_file=identity_template,
    )
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)

    install_host_mod.main()

    assert args.ssh_identity_file == str(expected_identity)
    server_gets = [c for c in client.calls if c[0] == "get" and c[1] == "/api/v1/servers"]
    assert len(server_gets) == 0, "the payload already has serverId/hostname - no lookup needed"


# --- .env read/write -------------------------------------------------------


def test_load_env_file_missing_returns_empty(install_host_mod, tmp_path):
    assert install_host_mod._load_env_file(tmp_path / "nope.env") == {}


def test_env_file_round_trip_preserves_unknown_lines(install_host_mod, tmp_path):
    path = tmp_path / ".env"
    path.write_text("# a comment\nKEEP_ME=1\nNETCUP_SCP_API_REFRESH_TOKEN=old\n")
    install_host_mod._write_env_file(path, {"NETCUP_SCP_API_REFRESH_TOKEN": "new-token"})
    content = path.read_text()
    assert "# a comment" in content
    assert "KEEP_ME=1" in content
    assert "NETCUP_SCP_API_REFRESH_TOKEN=new-token" in content
    assert "NETCUP_SCP_API_REFRESH_TOKEN=old" not in content
    assert install_host_mod._load_env_file(path)["NETCUP_SCP_API_REFRESH_TOKEN"] == "new-token"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_write_env_file_appends_new_key(install_host_mod, tmp_path):
    path = tmp_path / ".env"
    install_host_mod._write_env_file(path, {"NEW_KEY": "value"})
    assert install_host_mod._load_env_file(path)["NEW_KEY"] == "value"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_shared_env_path_prefers_cwd_then_falls_back_to_script_dir(install_host_mod, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    resolved = install_host_mod.netcup_scp_client.resolve_env_path()
    assert resolved == Path(install_host_mod.netcup_scp_client.__file__).resolve().parent / ".env"

    cwd_env = tmp_path / ".env"
    cwd_env.write_text("X=1\n")
    assert install_host_mod.netcup_scp_client.resolve_env_path() == cwd_env


# --- login (device-code OAuth flow) -----------------------------------------


def test_run_login_writes_refresh_token_on_first_poll(install_host_mod, tmp_path, monkeypatch):
    device_response = json.dumps({
        "device_code": "dc123", "user_code": "ABCD-EFGH",
        "verification_uri_complete": "https://example.com/verify?code=ABCD-EFGH",
        "interval": 0, "expires_in": 60,
    }).encode()
    token_response = json.dumps({"refresh_token": "brand-new-refresh-token"}).encode()
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        if calls["n"] == 1:
            return FakeHTTPResponse(device_response)
        return FakeHTTPResponse(token_response)

    monkeypatch.setattr(install_host_mod.netcup_scp_client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(install_host_mod.netcup_scp_client.time, "sleep", lambda s: None)

    env_path = tmp_path / ".env"
    rc = install_host_mod.netcup_scp_client.run_device_code_login(env_path)
    assert rc == 0
    assert install_host_mod._load_env_file(env_path)["NETCUP_SCP_API_REFRESH_TOKEN"] == "brand-new-refresh-token"
    assert stat.S_IMODE(env_path.stat().st_mode) == 0o600


def test_run_login_keeps_polling_through_authorization_pending(install_host_mod, tmp_path, monkeypatch):
    device_response = json.dumps({
        "device_code": "dc123", "interval": 0, "expires_in": 60,
        "verification_uri_complete": "https://example.com/verify",
    }).encode()
    token_response = json.dumps({"refresh_token": "eventual-token"}).encode()
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        if calls["n"] == 1:
            return FakeHTTPResponse(device_response)
        if calls["n"] in (2, 3):
            raise urllib.error.HTTPError(
                req.full_url, 400, "pending", None,
                io.BytesIO(json.dumps({"error": "authorization_pending"}).encode()),
            )
        return FakeHTTPResponse(token_response)

    monkeypatch.setattr(install_host_mod.netcup_scp_client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(install_host_mod.netcup_scp_client.time, "sleep", lambda s: None)

    env_path = tmp_path / ".env"
    rc = install_host_mod.netcup_scp_client.run_device_code_login(env_path)
    assert rc == 0
    assert install_host_mod._load_env_file(env_path)["NETCUP_SCP_API_REFRESH_TOKEN"] == "eventual-token"
    assert calls["n"] == 4


def test_run_login_ctrl_c_returns_clean_cancel(install_host_mod, tmp_path, monkeypatch, capsys):
    device_response = json.dumps({
        "device_code": "dc123", "interval": 0, "expires_in": 60,
        "verification_uri_complete": "https://example.com/verify",
    }).encode()
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        return FakeHTTPResponse(device_response)

    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(install_host_mod.netcup_scp_client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(install_host_mod.netcup_scp_client.time, "sleep", interrupt)

    rc = install_host_mod.netcup_scp_client.run_device_code_login(tmp_path / ".env")
    assert rc == 130
    assert calls["n"] == 1
    captured = capsys.readouterr()
    assert "Login cancelled." in captured.err
    assert "Traceback" not in captured.err


def test_run_login_fails_on_access_denied(install_host_mod, tmp_path, monkeypatch):
    device_response = json.dumps({
        "device_code": "dc123", "interval": 0, "expires_in": 60,
        "verification_uri_complete": "https://example.com/verify",
    }).encode()
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        if calls["n"] == 1:
            return FakeHTTPResponse(device_response)
        raise urllib.error.HTTPError(
            req.full_url, 400, "denied", None,
            io.BytesIO(json.dumps({"error": "access_denied"}).encode()),
        )

    monkeypatch.setattr(install_host_mod.netcup_scp_client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(install_host_mod.netcup_scp_client.time, "sleep", lambda s: None)

    rc = install_host_mod.netcup_scp_client.run_device_code_login(tmp_path / ".env")
    assert rc == 1
    assert not (tmp_path / ".env").exists()


def test_run_login_fails_cleanly_when_device_code_missing(install_host_mod, tmp_path, monkeypatch):
    """Adversarial-review regression: a device response with no device_code
    must not raise an unhandled KeyError."""
    device_response = json.dumps({"interval": 0, "expires_in": 60}).encode()
    monkeypatch.setattr(
        install_host_mod.netcup_scp_client.urllib.request, "urlopen", lambda req, timeout=30: FakeHTTPResponse(device_response)
    )
    rc = install_host_mod.netcup_scp_client.run_device_code_login(tmp_path / ".env")
    assert rc == 1
    assert not (tmp_path / ".env").exists()


def test_run_login_fails_cleanly_on_malformed_device_response(install_host_mod, tmp_path, monkeypatch):
    """Adversarial-review regression: a non-JSON body from the device-code
    endpoint must not raise an unhandled JSONDecodeError."""
    monkeypatch.setattr(
        install_host_mod.netcup_scp_client.urllib.request, "urlopen", lambda req, timeout=30: FakeHTTPResponse(b"not json")
    )
    rc = install_host_mod.netcup_scp_client.run_device_code_login(tmp_path / ".env")
    assert rc == 1


def test_run_login_fails_cleanly_on_non_object_device_response(install_host_mod, tmp_path, monkeypatch):
    monkeypatch.setattr(
        install_host_mod.netcup_scp_client.urllib.request,
        "urlopen",
        lambda req, timeout=30: FakeHTTPResponse(b"[]"),
    )
    rc = install_host_mod.netcup_scp_client.run_device_code_login(tmp_path / ".env")
    assert rc == 1


def test_run_login_fails_cleanly_on_non_json_error_body(install_host_mod, tmp_path, monkeypatch):
    """Adversarial-review regression: an HTTPError with a non-JSON body
    (e.g. an HTML gateway-error page during the poll window) must not raise
    an unhandled JSONDecodeError from inside the except clause itself."""
    device_response = json.dumps({
        "device_code": "dc123", "interval": 0, "expires_in": 60,
        "verification_uri_complete": "https://example.com/verify",
    }).encode()
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        if calls["n"] == 1:
            return FakeHTTPResponse(device_response)
        raise urllib.error.HTTPError(req.full_url, 502, "bad gateway", None, io.BytesIO(b"<html>502</html>"))

    monkeypatch.setattr(install_host_mod.netcup_scp_client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(install_host_mod.netcup_scp_client.time, "sleep", lambda s: None)

    rc = install_host_mod.netcup_scp_client.run_device_code_login(tmp_path / ".env")
    assert rc == 1
    assert not (tmp_path / ".env").exists()


def test_run_login_fails_cleanly_on_malformed_token_response(install_host_mod, tmp_path, monkeypatch):
    """Adversarial-review regression: a 200-status but non-JSON token
    response must not raise an unhandled JSONDecodeError."""
    device_response = json.dumps({
        "device_code": "dc123", "interval": 0, "expires_in": 60,
        "verification_uri_complete": "https://example.com/verify",
    }).encode()
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        if calls["n"] == 1:
            return FakeHTTPResponse(device_response)
        return FakeHTTPResponse(b"not json")

    monkeypatch.setattr(install_host_mod.netcup_scp_client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(install_host_mod.netcup_scp_client.time, "sleep", lambda s: None)

    rc = install_host_mod.netcup_scp_client.run_device_code_login(tmp_path / ".env")
    assert rc == 1


# --- wizard/configure/strict install configuration --------------------------


def test_strict_install_config_requires_image_flavour(install_host_mod):
    errors = install_host_mod._validate_installation_payload(
        {"serverId": 42, "diskName": "vda"},
        require_complete=True,
    )
    assert "imageFlavourId" in " ".join(errors)


def test_strict_install_config_allows_plain_image_without_customscript(install_host_mod):
    assert install_host_mod._validate_installation_payload(
        {"serverId": 42, "imageFlavourId": 128, "diskName": "vda"},
        require_complete=True,
    ) == []


def test_file_install_without_customscript_does_not_generate_controller_key(
    install_host_mod, tmp_path, fake_client, monkeypatch
):
    config = tmp_path / "plain-image.jsonc"
    config.write_text('{"serverId": 42, "imageFlavourId": 128, "diskName": "vda"}\n')
    client = fake_client(
        get_responses=[
            {"id": 42, "name": "v4200000000000000000", "hostname": "plain.example"},
            {"id": 42, "name": "v4200000000000000000", "hostname": "plain.example"},
        ],
        allow=("get",),
    )
    args = types.SimpleNamespace(
        command="install", config_path=str(config), payload=None, debug=False,
        attach_only=False, dry_run=True, yes=True, no_monitor=False,
        monitor=False, ssh_identity_file=None, ssh_key_ids=None,
        host_controller_key="remove", local_controller_key="retain",
    )
    args.verb = args.command
    monkeypatch.setattr(install_host_mod, "get_access_token", lambda rt: "fake-token")
    monkeypatch.setenv("NETCUP_SCP_API_REFRESH_TOKEN", "fake-refresh-token")
    monkeypatch.setattr(install_host_mod, "NetcupSCPClient", lambda *a, **kw: client)
    monkeypatch.setattr(
        install_host_mod,
        "_resolve_or_create_controller_identity",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("plain image must not create a controller key")),
    )
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)
    install_host_mod.main(["install", "--config", str(config), "--dry-run", "--yes"])


def test_main_configure_is_the_same_target_picker_flow_as_wizard(
    install_host_mod, tmp_path, fake_client, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(install_host_mod, "SERVER_NAME", "test-server")
    monkeypatch.setattr(install_host_mod, "get_access_token", lambda rt: "fake-token")
    monkeypatch.setenv("NETCUP_SCP_API_REFRESH_TOKEN", "fake-refresh-token")

    args = types.SimpleNamespace(
        command="configure", config_path=None, payload=None, debug=False,
        attach_only=False, dry_run=True, yes=True, custom_script_file=None,
        image="2", ssh_identity_file=None, ssh_key_ids=None, no_monitor=False,
        monitor=False, local_controller_key="retain",
    )
    client = _fake_gather_client(fake_client)
    _patch_main_for_interactive_dry_run(install_host_mod, monkeypatch, client, args)

    install_host_mod.main()
    assert not any(call[0] == "post" for call in client.calls)


# --- command positional argument --------------------------------------------


def test_parse_args_accepts_installer_commands_and_bare_invocation_prints_help(install_host_mod, monkeypatch, capsys):
    with pytest.raises(UsageError, match="invalid choice"):
        install_host_mod.parse_args(["login"])
    assert install_host_mod.parse_args(["configure"]).command == "configure"
    assert install_host_mod.parse_args(["wizard"]).command == "wizard"
    assert install_host_mod.parse_args(["install"]).command == "install"
    assert install_host_mod.parse_args(
        ["wizard", "--custom-script-file", "bundle.json"]
    ).custom_script_file == "bundle.json"
    assert install_host_mod.main([]) == 0
    assert install_host_mod.IDENTITY.headline in capsys.readouterr().out


def test_parse_args_accepts_explicit_existing_ssh_key_ids(install_host_mod, monkeypatch):
    assert install_host_mod.parse_args(
        ["install", "--ssh-key-id", "10", "--ssh-key-id", "20"]
    ).ssh_key_ids == [10, 20]


def test_monitor_mode_mutex_refuses_before_loading_environment_or_settings(
    install_host_mod, monkeypatch
):
    module = install_host_mod

    def forbidden(*args, **kwargs):
        pytest.fail("conflicting monitor flags reached runtime configuration")

    monkeypatch.setattr(module, "load_env_file", forbidden)
    monkeypatch.setattr(module, "_load_runtime_settings", forbidden)
    stdout, stderr = io.StringIO(), io.StringIO()

    status = module.build_cli().run(
        argv=["wizard", "--monitor", "--no-monitor"],
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 2
    assert "not allowed with argument" in stderr.getvalue()


def test_parse_args_rejects_removed_poweroff_option(install_host_mod, monkeypatch):
    with pytest.raises(UsageError, match="unrecognized arguments"):
        install_host_mod.parse_args(["install", "--poweroff"])


@pytest.mark.parametrize("local", ["remove", "retain"])
def test_controller_retention_accepts_local_outcomes(install_host_mod, local):
    args = types.SimpleNamespace(local_controller_key=local)
    install_host_mod._validate_controller_retention(args)
    assert args.local_controller_key == local


def test_controller_retention_rejects_invalid_local_value(install_host_mod):
    args = types.SimpleNamespace(local_controller_key="later")
    with pytest.raises(CliFailure, match="local controller-key retention"):
        install_host_mod._validate_controller_retention(args)


def test_foreign_attempt_marker_does_not_complete_an_earlier_failed_attempt(
    install_host_mod, tmp_path, monkeypatch
):
    monkeypatch.syspath_prepend(str(DEBIAN_PACKAGE_ROOT))
    from debian_install_v2 import customscript
    from debian_install_v2.config import Config

    state_dir = tmp_path / "bootstrap"
    state_dir.mkdir()
    # The launcher writes an absolute system marker, so executing it must be relocated into tmp_path.
    monkeypatch.setattr(
        customscript,
        "CUSTOMSCRIPT_COMPLETE_MARKER_PATH",
        str(tmp_path / "var-lib-vbpub" / "customscript-complete"),
    )
    bundle = customscript.build_customscript_bundle(
        Config(state_dir=str(state_dir), credential_mode="systemd")
    )
    bundle_path = tmp_path / "saved-bundle.json"
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")

    producer_module = install_host_mod._producer_customscript_module(str(bundle_path))
    minted = iter(("a" * 32, "b" * 32))
    monkeypatch.setattr(producer_module.secrets, "token_hex", lambda _digits: next(minted))

    def materialize_saved_bundle():
        script, marker, anchor = install_host_mod._load_custom_script_file(str(bundle_path))
        args = types.SimpleNamespace(completion_marker=None, completion_attempt_token=None)
        script, marker, token, generated = install_host_mod._bind_completion_attempt(
            args,
            script,
            advertised_marker=marker,
            advertised_anchor=anchor,
            source=str(bundle_path),
        )
        assert generated is True
        return script, marker, token

    def launcher_source(bundle):
        tokens = shlex.split(bundle)
        python_index = tokens.index("python3")
        return tokens[python_index + 2].replace(
            "/root/custom_script*",
            str(tmp_path / "custom_script*"),
        )

    class Response:
        def __init__(self, source):
            self.source = source

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return self.source

    def execute(custom_script, source):
        monkeypatch.setattr(
            urllib.request,
            "urlopen",
            lambda *_args, **_kwargs: Response(source),
        )
        with pytest.raises(SystemExit) as exit_info:
            exec(compile(launcher_source(custom_script), "<generated-bootstrap-launcher>", "exec"), {
                "__name__": "__main__",
                "__file__": "<generated-bootstrap-launcher>",
            })
        return exit_info.value.code

    script_a, marker, attempt_a = materialize_saved_bundle()
    script_b, marker_b, attempt_b = materialize_saved_bundle()
    assert attempt_a != attempt_b
    assert script_a != script_b
    assert marker == marker_b
    assert execute(script_a, b"raise SystemExit(1)") == 1
    assert execute(script_b, b"pass") == 0
    marker = Path(marker_b)
    assert marker.read_text(encoding="utf-8") == attempt_b + "\n"

    monkeypatch.setattr(install_host_mod, "_tcp_port_open", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        install_host_mod,
        "_build_ssh_cmd_base",
        lambda *_args, **_kwargs: ["bash", "-c"],
    )
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="does not contain this attempt's token"):
        install_host_mod._wait_for_completion_marker(
            host="host.example.test",
            user="root",
            identity_file=None,
            poll_interval=1.0,
            max_wait_seconds=1.0,
            marker=str(marker),
            monitor_log_path=tmp_path / "attempt-a-monitor.log",
            completion_attempt_token=attempt_a,
        )

    install_host_mod._wait_for_completion_marker(
        host="host.example.test",
        user="root",
        identity_file=None,
        poll_interval=1.0,
        max_wait_seconds=1.0,
        marker=str(marker),
        monitor_log_path=tmp_path / "attempt-b-monitor.log",
        completion_attempt_token=attempt_b,
    )


def test_unobserved_stage1_marker_fails_the_install_command(
    install_host_mod, tmp_path, monkeypatch, capsys, fake_client
):
    task_dir = tmp_path / "bootstrap"
    task_dir.mkdir()
    (task_dir / "stage2_done").write_text("rc=0\n", encoding="utf-8")
    marker = str(task_dir / "stage1_done")
    assert not Path(marker).exists()

    marker_error = f"timed out waiting for customScript completion marker {marker!r} after 1s"

    def marker_never_appears(**_kwargs):
        raise TimeoutError(marker_error)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(install_host_mod, "_wait_for_completion_marker", marker_never_appears)
    identity = task_dir / "controller-key"
    public_key = Path(f"{identity}.pub")
    identity.write_text("private placeholder\n", encoding="utf-8")
    public_key.write_text("ssh-ed25519 AAAAfakekey vbpub-test\n", encoding="utf-8")
    client = fake_client(get_responses=[{"state": "FINISHED"}], allow=("get",))
    observed = install_host_mod.monitor_task(
        client,
        "task-1",
        poll_interval=1.0,
        ssh_host="host.example.test",
        attach_custom_script=False,
        completion_marker=marker,
        completion_wait_seconds=1.0,
    )
    assert observed["custom_script_completed"] is False
    assert observed["custom_script_completion_marker"] == marker
    assert observed["custom_script_completion_error"] == marker_error

    run = run_install_host(
        install_host_mod,
        [
            "wizard", "--yes", "--monitor",
            "--completion-marker", marker,
            "--image", "2",
            "--ssh-identity-file", str(identity),
            "--local-controller-key", "remove",
        ],
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        capsys=capsys,
        fake_client=fake_client,
        scenario="gather",
        monitor_calls=[],
        monitor_result=observed,
    )
    assert run.status == 1
    assert f"customScript completion marker {marker!r} was not observed" in run.err
    assert marker_error in run.err
    assert identity.exists()
    assert public_key.exists()


@pytest.mark.parametrize(
    ("state", "expected_error"),
    [
        (
            "ERROR",
            "task ended in state ERROR; the declared customScript completion marker was not observed",
        ),
        (
            "FINISHED",
            "no SSH host was available to observe the declared customScript completion marker",
        ),
    ],
)
def test_terminal_task_without_observed_marker_fails_the_install_command(
    install_host_mod, tmp_path, monkeypatch, capsys, fake_client,
    state, expected_error,
):
    marker = str(tmp_path / "bootstrap" / "stage1_done")
    (tmp_path / "bootstrap").mkdir()
    monkeypatch.chdir(tmp_path)
    client = fake_client(get_responses=[{"state": state}], allow=("get",))
    observed = install_host_mod.monitor_task(
        client,
        "task-1",
        poll_interval=1.0,
        ssh_host=None,
        attach_custom_script=False,
        completion_marker=marker,
        completion_wait_seconds=1.0,
    )
    assert observed["custom_script_completed"] is False
    assert observed["custom_script_completion_marker"] == marker
    assert observed["custom_script_completion_error"] == expected_error

    run = run_install_host(
        install_host_mod,
        ["wizard", "--yes", "--monitor", "--completion-marker", marker, "--image", "2"],
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        capsys=capsys,
        fake_client=fake_client,
        scenario="gather",
        monitor_calls=[],
        monitor_result=observed,
    )
    assert run.status == 1
    assert expected_error in run.err


def test_completion_enforcement_uses_the_observed_flag(install_host_mod):
    marker = "/var/lib/vbpub/bootstrap/stage1_done"
    install_host_mod._enforce_custom_script_completion({
        "custom_script_completed": True,
        "custom_script_completion_marker": marker,
        "custom_script_completion_error": "stale error",
    })
    with pytest.raises(CliFailure, match="no completion observation error was recorded"):
        install_host_mod._enforce_custom_script_completion({
            "custom_script_completed": False,
            "custom_script_completion_marker": marker,
            "custom_script_completion_error": "",
        })


def test_interrupted_monitor_records_unobserved_marker_and_fails(
    install_host_mod, tmp_path, monkeypatch, fake_client,
):
    marker = str(tmp_path / "bootstrap" / "stage1_done")
    (tmp_path / "bootstrap").mkdir()
    monkeypatch.chdir(tmp_path)

    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(install_host_mod.time, "sleep", interrupt)
    client = fake_client(get_responses=[{"state": "RUNNING"}], allow=("get",))

    interrupted = install_host_mod.monitor_task(
        client,
        "task-1",
        poll_interval=1.0,
        ssh_host=None,
        attach_custom_script=False,
        completion_marker=marker,
    )

    assert interrupted["custom_script_completed"] is False
    assert interrupted["custom_script_completion_marker"] == marker
    assert "interrupted before the completion marker was observed" in (
        interrupted["custom_script_completion_error"]
    )
    with pytest.raises(CliFailure) as exc_info:
        install_host_mod._enforce_custom_script_completion(interrupted)
    assert exc_info.value.exit_code == 1


def test_interrupted_monitor_without_marker_keeps_the_legacy_return(
    install_host_mod, tmp_path, monkeypatch, fake_client,
):
    monkeypatch.chdir(tmp_path)

    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(install_host_mod.time, "sleep", interrupt)
    client = fake_client(get_responses=[{"state": "RUNNING"}], allow=("get",))

    interrupted = install_host_mod.monitor_task(
        client,
        "task-1",
        poll_interval=1.0,
        ssh_host=None,
        attach_custom_script=False,
        completion_marker=None,
    )

    assert "custom_script_completion_error" not in interrupted
    assert "custom_script_completion_marker" not in interrupted
    install_host_mod._enforce_custom_script_completion(interrupted)


def test_parse_args_exposes_only_long_help(install_host_mod, monkeypatch, capsys):
    assert install_host_mod.main(["--help"]) == 0
    help_out = capsys.readouterr().out
    assert "--help" in help_out
    assert "[-h]" not in help_out


def test_load_custom_script_file_accepts_generator_bundle(install_host_mod, tmp_path):
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps({
        "config": {"schema_version": 1},
        "customScript": "echo install",
        "completionMarker": "/run/example/done",
        "attemptToken": "a" * 32,
    }))
    assert install_host_mod._load_custom_script_file(str(path)) == (
        "echo install",
        "/run/example/done",
        "a" * 32,
    )


def test_load_custom_script_file_accepts_plain_command(install_host_mod, tmp_path):
    path = tmp_path / "customscript.sh"
    path.write_text("echo install\n")
    assert install_host_mod._load_custom_script_file(str(path)) == (
        "echo install", None, None,
    )


def test_load_custom_script_file_rejects_invalid_marker(install_host_mod, tmp_path):
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps({"customScript": "echo install", "completionMarker": "relative"}))
    with pytest.raises(CliFailure, match="absolute remote path"):
        install_host_mod._load_custom_script_file(str(path))


def test_load_custom_script_file_rejects_invalid_attempt_token(install_host_mod, tmp_path):
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps({
        "customScript": "echo install",
        "completionMarker": "/run/example/done",
        "attemptToken": "not-a-token",
    }))
    with pytest.raises(CliFailure, match="32 hex characters"):
        install_host_mod._load_custom_script_file(str(path))


def test_v2_bundle_with_marker_requires_attempt_token(install_host_mod, tmp_path):
    config = {"schema_version": 1}
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps({
        "config": config,
        "customScript": _v2_script(config),
        "completionMarker": "/run/example/done",
    }), encoding="utf-8")
    with pytest.raises(CliFailure, match="presence-only marker cannot certify"):
        install_host_mod._load_custom_script_file(str(path))


def test_direct_marker_must_agree_with_advertised_generic_marker(install_host_mod):
    args = types.SimpleNamespace(
        completion_marker="/run/from-cli",
        completion_attempt_token=None,
    )
    with pytest.raises(CliFailure, match="disagrees with completionMarker"):
        install_host_mod._bind_completion_attempt(
            args,
            "echo generic",
            advertised_marker="/run/from-bundle",
            advertised_anchor="a" * 32,
            source="generic-bundle.json",
        )


def _debian_v2_bundle(install_host_mod, monkeypatch, state_dir, *, attempt_token=None):
    monkeypatch.syspath_prepend(str(DEBIAN_PACKAGE_ROOT))
    from debian_install_v2.config import Config
    from debian_install_v2.customscript import build_customscript_bundle

    return build_customscript_bundle(
        Config(state_dir=str(state_dir), credential_mode="systemd"),
        attempt_token=attempt_token,
    )


def _round7_bundle(install_host_mod, monkeypatch, state_dir, *, attempt_token):
    """Return the historical launcher shape while retaining a valid v2 config."""
    bundle = _debian_v2_bundle(
        install_host_mod,
        monkeypatch,
        state_dir,
        attempt_token=attempt_token,
    )
    marker = state_dir / "customscript_done"
    launcher = (
        "import glob, json, os, sys\n"
        f"marker = {str(marker)!r}\n"
        f"attempt_token = {attempt_token!r}\n"
        "stage1_marker = os.path.join(os.path.dirname(marker), 'stage1_done')\n"
        "state_path = os.path.join(os.path.dirname(marker), 'state.json')\n"
        "stage2_done = os.path.join(os.path.dirname(marker), 'stage2_done')\n"
        "sentinel = os.path.join("
        "os.path.dirname(marker), 'stage2_installer_complete')\n"
    )
    tokens = shlex.split(bundle["customScript"])
    python_index = tokens.index("python3")
    tokens[python_index + 2] = launcher
    return {
        **bundle,
        "customScript": shlex.join(tokens),
        "completionMarker": str(marker),
        "attemptToken": attempt_token,
    }


def test_file_driven_v2_marker_without_anchor_is_refused_before_authentication(
    install_host_mod, tmp_path, monkeypatch, capsys, fake_client
):
    state_dir = tmp_path / "bootstrap"
    state_dir.mkdir()
    bundle = _debian_v2_bundle(install_host_mod, monkeypatch, state_dir)
    config = {
        "serverId": 42,
        "hostname": "target.example",
        "imageFlavourId": 128,
        "diskName": "vda",
        "sshKeyIds": [1],
        "customScript": bundle["customScript"],
        "completionMarker": bundle["completionMarker"],
    }
    config_path = tmp_path / "target.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    run = run_install_host(
        install_host_mod,
        ["install", "--config", str(config_path), "--dry-run", "--yes"],
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        capsys=capsys,
        fake_client=fake_client,
        scenario="none",
    )

    assert run.status == 2
    assert "presence-only marker cannot certify" in run.err
    assert run.calls == []


def test_file_driven_v2_metadata_materializes_one_attempt_and_is_not_sent(
    install_host_mod, tmp_path, monkeypatch, capsys, fake_client
):
    state_dir = tmp_path / "bootstrap"
    state_dir.mkdir()
    bundle = _debian_v2_bundle(install_host_mod, monkeypatch, state_dir)
    config = {
        "serverId": 42,
        "hostname": "target.example",
        "imageFlavourId": 128,
        "diskName": "vda",
        "sshKeyIds": [1],
        "customScript": bundle["customScript"],
        "completionMarker": bundle["completionMarker"],
        "attemptToken": bundle["attemptToken"],
    }
    config_path = tmp_path / "target.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monitor_calls = []

    run = run_install_host(
        install_host_mod,
        [
            "install", "--config", str(config_path), "--yes",
            "--no-attach-custom-script",
        ],
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        capsys=capsys,
        fake_client=fake_client,
        scenario="file",
        monitor_calls=monitor_calls,
    )

    assert run.status == 0, run.err
    assert len(monitor_calls) == 1
    token = monitor_calls[0]["completion_attempt_token"]
    assert re.fullmatch(r"[0-9a-f]{32}", token)
    assert token != bundle["attemptToken"]
    assert monitor_calls[0]["completion_marker"] == bundle["completionMarker"]
    post = next(call for call in run.calls if call[0] == "post")
    sent = post[2]
    assert "completionMarker" not in sent
    assert "attemptToken" not in sent
    producer_module = install_host_mod._producer_customscript_module(str(config_path))
    assert producer_module.customscript_attempt_contract(sent["customScript"])[1] == token


def test_direct_install_from_payload_materializes_v2_metadata(
    install_host_mod, tmp_path, monkeypatch, fake_client, capsys
):
    state_dir = tmp_path / "bootstrap"
    state_dir.mkdir()
    bundle = _debian_v2_bundle(install_host_mod, monkeypatch, state_dir)
    payload_path = tmp_path / "target.json"
    payload_path.write_text(json.dumps({
        "serverId": 42,
        "hostname": "target.example",
        "imageFlavourId": 128,
        "diskName": "vda",
        "sshKeyIds": [1],
        "customScript": bundle["customScript"],
        "completionMarker": bundle["completionMarker"],
        "attemptToken": bundle["attemptToken"],
    }), encoding="utf-8")
    args = types.SimpleNamespace(
        dry_run=True,
        yes=True,
        ssh_identity_file=None,
        ssh_key_ids=None,
    )
    client = fake_client(get_responses=[dict(SERVER_RECORD)] * 2, allow=("get",))

    install_host_mod.install_from_payload(
        client,
        str(payload_path),
        args,
        require_complete=True,
    )

    assert args.completion_marker == bundle["completionMarker"]
    assert re.fullmatch(r"[0-9a-f]{32}", args.completion_attempt_token)
    assert args.completion_attempt_token != bundle["attemptToken"]
    output = capsys.readouterr().out
    assert f"[payload] completion attempt token={args.completion_attempt_token}" in output
    assert not any(call[0] == "post" for call in client.calls)


def test_round7_saved_bundle_token_is_only_a_replacement_anchor(
    install_host_mod, tmp_path, monkeypatch
):
    state_dir = tmp_path / "bootstrap"
    state_dir.mkdir()
    current_bundle = _debian_v2_bundle(install_host_mod, monkeypatch, state_dir)
    legacy_bundle = _round7_bundle(
        install_host_mod,
        monkeypatch,
        state_dir,
        attempt_token="c" * 32,
    )
    bundle_path = tmp_path / "round7-bundle.json"
    bundle_path.write_text(json.dumps(legacy_bundle), encoding="utf-8")
    producer_module = install_host_mod._producer_customscript_module(str(bundle_path))
    assert (
        current_bundle["completionMarker"]
        == producer_module.CUSTOMSCRIPT_COMPLETE_MARKER_PATH
    )
    assert legacy_bundle["completionMarker"] == str(state_dir / "customscript_done")
    assert legacy_bundle["completionMarker"] != current_bundle["completionMarker"]
    assert producer_module.customscript_attempt_contract(
        legacy_bundle["customScript"]
    ) == (
        legacy_bundle["completionMarker"],
        legacy_bundle["attemptToken"],
        str(state_dir),
    )
    minted = iter(("d" * 32, "e" * 32))
    monkeypatch.setattr(producer_module.secrets, "token_hex", lambda _digits: next(minted))

    def materialize():
        script, marker, anchor = install_host_mod._load_custom_script_file(str(bundle_path))
        args = types.SimpleNamespace(completion_marker=None, completion_attempt_token=None)
        script, marker, token, generated = install_host_mod._bind_completion_attempt(
            args,
            script,
            advertised_marker=marker,
            advertised_anchor=anchor,
            source=str(bundle_path),
        )
        assert generated is True
        return script, marker, token

    first_script, first_marker, first_token = materialize()
    second_script, second_marker, second_token = materialize()
    assert first_marker == second_marker == legacy_bundle["completionMarker"]
    assert (first_token, second_token) == ("d" * 32, "e" * 32)
    assert first_script != second_script
    assert install_host_mod._generated_attempt_contract(
        first_script, source=str(bundle_path), required=True
    ) == (
        legacy_bundle["completionMarker"],
        first_token,
        str(state_dir),
    )
    assert install_host_mod._generated_attempt_contract(
        second_script, source=str(bundle_path), required=True
    ) == (
        legacy_bundle["completionMarker"],
        second_token,
        str(state_dir),
    )
