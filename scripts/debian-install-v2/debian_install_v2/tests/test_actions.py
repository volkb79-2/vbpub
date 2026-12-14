from __future__ import annotations

import subprocess

import pytest

from debian_install_v2.actions import ActionError, HostActions


def test_relative_command_is_refused_before_execution():
    actions = HostActions(dry_run=True)
    with pytest.raises(ActionError, match="absolute executable"):
        actions.run(["reboot"])
    assert actions.planned == []


def test_unallowlisted_executable_and_option_are_refused():
    actions = HostActions(dry_run=True)
    with pytest.raises(ActionError, match="not on the action allowlist"):
        actions.run(["/bin/rm", "-rf", "/"])
    with pytest.raises(ActionError, match="not allowlisted"):
        actions.run(["/usr/bin/sfdisk", "--apocalypse", "/dev/vda"])
    assert not any(action.argv[0] == "/bin/rm" for action in actions.planned)


def test_host_facts_new_allowlist_entries_accept_only_their_declared_flags():
    actions = HostActions(dry_run=True)
    # Accepted (host_facts.py's exact call shapes):
    actions.run(["/usr/bin/lspci"])
    actions.run(["/usr/bin/systemd-detect-virt"])
    actions.run(["/usr/sbin/ip", "-j", "addr", "show"])
    actions.run(["/usr/sbin/ip", "-j", "route", "show", "default"])
    actions.run(["/usr/sbin/sshd", "-T"])
    assert len(actions.planned) == 5
    # ip/sshd declare a specific flag set, so an out-of-set flag is refused
    # (unlike lspci/systemd-detect-virt, which - like curl/dd/blkid elsewhere
    # in this allowlist - declare an empty set, meaning "no flag validation
    # for this simple/harmless command", not "zero flags accepted").
    with pytest.raises(ActionError, match="not allowlisted"):
        actions.run(["/usr/sbin/ip", "-6", "addr", "show"])
    with pytest.raises(ActionError, match="not allowlisted"):
        actions.run(["/usr/sbin/sshd", "-t"])


def test_cloud_init_allowlist_accepts_only_the_two_cleanup_invocations():
    actions = HostActions(dry_run=True)
    actions.run(["/usr/bin/cloud-init", "clean"], dangerous=True)
    actions.run(
        ["/usr/bin/cloud-init", "clean", "--logs", "--seed"],
        dangerous=True,
    )
    assert [action.argv for action in actions.planned] == [
        ("/usr/bin/cloud-init", "clean"),
        ("/usr/bin/cloud-init", "clean", "--logs", "--seed"),
    ]
    for argv in (
        ["/usr/bin/cloud-init", "status"],
        ["/usr/bin/cloud-init", "clean", "--configs", "all"],
        ["/usr/bin/cloud-init", "clean", "--machine-id"],
        ["/usr/bin/cloud-init", "clean", "--reboot"],
    ):
        with pytest.raises(ActionError, match="cloud-init invocation is not allowlisted"):
            actions.run(argv)


def test_dry_run_records_but_does_not_execute():
    actions = HostActions(dry_run=True)
    actions.run(["/usr/sbin/swapoff", "-a"], description="disable existing swap before formatting fresh devices", dangerous=True)
    actions.write_file("/tmp/vbpub-dry-run-test", "planned")
    assert [action.description for action in actions.planned] == [
        "disable existing swap before formatting fresh devices",
        "write /tmp/vbpub-dry-run-test",
    ]
    from pathlib import Path
    assert not Path("/tmp/vbpub-dry-run-test").exists()


def test_separate_stderr_keeps_probe_diagnostics_out_of_the_value(monkeypatch):
    calls: list[dict[str, object]] = []

    def fake_run(argv, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(
            argv,
            0,
            stdout="rw,size=8G\n",
            stderr="LIBMOUNT_DEBUG: diagnostic only\n",
        )

    monkeypatch.setattr("debian_install_v2.actions.subprocess.run", fake_run)
    actions = HostActions()
    output = actions.run(
        ["/usr/bin/findmnt", "-rn", "-o", "OPTIONS", "/tmp"],
        merge_stderr=False,
    )
    assert output == "rw,size=8G\n"
    assert calls[0]["stderr"] is subprocess.PIPE


def test_bounded_run_with_separate_stderr_returns_only_stdout(monkeypatch):
    """The timeout path applies merge_stderr=False without folding diagnostics into the value."""
    spawn_calls: list[dict[str, object]] = []
    communicate_calls: list[tuple[str | None, float]] = []

    class FakePopen:
        def __init__(self, argv, **kwargs):
            spawn_calls.append({"argv": argv, **kwargs})
            self.returncode = 0
            self.stdout = None
            self.stdin = None

        def communicate(self, input=None, timeout=None):
            communicate_calls.append((input, timeout))
            return "rw,size=8G\n", "LIBMOUNT_DEBUG: diagnostic only\n"

    monkeypatch.setattr("debian_install_v2.actions.subprocess.Popen", FakePopen)
    actions = HostActions()
    output = actions.run(
        ["/usr/bin/findmnt", "-rn", "-o", "OPTIONS", "/tmp"],
        timeout=1.0,
        merge_stderr=False,
    )
    assert output == "rw,size=8G\n"
    assert spawn_calls[0]["argv"] == ["/usr/bin/findmnt", "-rn", "-o", "OPTIONS", "/tmp"]
    assert spawn_calls[0]["stderr"] is subprocess.PIPE
    assert communicate_calls == [(None, 1.0)]
