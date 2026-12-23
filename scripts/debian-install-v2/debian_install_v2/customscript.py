"""Build a provider-neutral command/config bundle for remote bootstrap."""

from __future__ import annotations

import ast
import json
import os
import re
import secrets
import shlex
import subprocess
import urllib.parse
from dataclasses import asdict
from typing import Any

from .config import Config, validate_config
from .installer import (
    CUSTOMSCRIPT_COMPLETE_MARKER_PATH,
    INSTALL_COMPLETE_MARKER,
    STAGE2_INSTALLER_COMPLETE_SENTINEL,
)
from .templates import STAGE1_COMPLETE_MARKER

REPO_URL_DEFAULT = "https://github.com/volkb79-2/vbpub"
REPO_BRANCH_DEFAULT = "main"
BOOTSTRAP_URL_TEMPLATE = (
    "https://raw.githubusercontent.com/volkb79-2/vbpub/"
    "{branch}/scripts/debian-install-v2/bootstrap-remote.py"
)
CONTROLLER_SSH_PUBKEY_MARKER = "{{CONTROLLER_SSH_PUBKEY}}"
ATTEMPT_TOKEN_HEX_DIGITS = 32
ATTEMPT_TOKEN_PLACEHOLDER = "0" * ATTEMPT_TOKEN_HEX_DIGITS
_ATTEMPT_TOKEN_RE = re.compile(rf"[0-9a-f]{{{ATTEMPT_TOKEN_HEX_DIGITS}}}")
_PYTHON_LINE_END_RE = re.compile(r"\r\n|\r|\n")


def _validate_source(value: str, name: str, *, url: bool = True) -> str:
    value = str(value).strip()
    if not value or any(char.isspace() for char in value):
        raise ValueError(f"{name} must be non-empty and contain no whitespace")
    if url and not value.startswith("https://"):
        raise ValueError(f"{name} must be an https:// URL without whitespace")
    return value


def _validate_attempt_token(value: str | None) -> str:
    """Return a lower-case attempt-token template or legacy anchor."""
    if value is None:
        return ATTEMPT_TOKEN_PLACEHOLDER
    token = str(value).strip().lower()
    if not _ATTEMPT_TOKEN_RE.fullmatch(token):
        raise ValueError(
            f"attempt_token must be exactly {ATTEMPT_TOKEN_HEX_DIGITS} hex characters"
        )
    return token


def mint_attempt_token() -> str:
    """Mint one launch-attempt token, never the bundle's replacement anchor."""
    while True:
        token = secrets.token_hex(ATTEMPT_TOKEN_HEX_DIGITS // 2)
        if token != ATTEMPT_TOKEN_PLACEHOLDER:
            return token


def _launcher_source_from_command(custom_script: str) -> str:
    """Return the generated Python launcher source from a customScript command."""
    try:
        tokens = shlex.split(custom_script)
    except ValueError as exc:
        raise ValueError("customScript has malformed shell quoting") from exc
    positions = [index for index, token in enumerate(tokens) if token == "python3"]
    if len(positions) != 1:
        raise ValueError("customScript has no single generated python3 launcher")
    index = positions[0]
    if index + 2 >= len(tokens) or tokens[index + 1] != "-c":
        raise ValueError("customScript has no generated python3 -c launcher")
    return tokens[index + 2]


def _attempt_contract_node(custom_script: str) -> tuple[str, str, str, ast.Assign]:
    """Return the marker, state directory, anchor, and token assignment.

    Current launchers assign the state directory explicitly. A round-7
    launcher has no ``state_dir`` name at all and historically derived its
    state-relative files from ``os.path.dirname(marker)``; that source is
    accepted and the derived directory is returned. A current launcher whose
    ``state_dir`` assignment was removed still references the name and is
    refused rather than being mistaken for the legacy shape.
    """
    source = _launcher_source_from_command(custom_script)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError("generated launcher source does not parse") from exc
    contract_names = {"marker", "state_dir", "attempt_token"}
    values: dict[str, str] = {}
    assignment_node: ast.Assign | None = None
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id not in contract_names:
            continue
        name = target.id
        if name in values:
            raise ValueError(f"generated launcher has duplicate {name} assignments")
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"generated launcher {name} is not a string literal") from exc
        if not isinstance(value, str):
            raise ValueError(f"generated launcher {name} is not a string literal")
        values[name] = value
        if name == "attempt_token":
            assignment_node = node
    if "marker" not in values or "attempt_token" not in values:
        raise ValueError(
            "generated launcher has no complete marker/attempt_token contract"
        )
    marker = values["marker"]
    if not marker.startswith("/") or any(char in marker for char in "\r\n\x00"):
        raise ValueError("generated launcher completion marker is not an absolute clean path")
    state_dir = values.get("state_dir")
    if state_dir is None:
        if any(
            isinstance(node, ast.Name) and node.id == "state_dir"
            for node in ast.walk(tree)
        ):
            raise ValueError(
                "generated launcher references state_dir but has no "
                "string-literal state_dir assignment"
            )
        state_dir = os.path.dirname(marker)
    elif not state_dir.startswith("/") or any(char in state_dir for char in "\r\n\x00"):
        raise ValueError("generated launcher state directory is not an absolute clean path")
    anchor = _validate_attempt_token(values["attempt_token"])
    if assignment_node is None:
        raise ValueError("generated launcher has no attempt_token assignment node")
    return marker, state_dir, anchor, assignment_node


def _ast_node_offsets(source: str, node: ast.AST) -> tuple[int, int]:
    """Return UTF-8 byte offsets for one AST node's exact source range."""
    if (
        node.end_lineno is None
        or node.end_col_offset is None
        or node.lineno < 1
        or node.end_lineno < node.lineno
    ):
        raise ValueError("generated launcher attempt_token assignment has no source range")
    line_starts = [0]
    line_start = 0
    byte_offset = 0
    for match in _PYTHON_LINE_END_RE.finditer(source):
        byte_offset += len(source[line_start:match.end()].encode("utf-8"))
        line_starts.append(byte_offset)
        line_start = match.end()
    try:
        start = line_starts[node.lineno - 1] + node.col_offset
        end = line_starts[node.end_lineno - 1] + node.end_col_offset
    except IndexError as exc:
        raise ValueError(
            "generated launcher attempt_token assignment has an invalid source range"
        ) from exc
    if start >= end:
        raise ValueError("generated launcher attempt_token assignment has an empty source range")
    return start, end


def customscript_attempt_contract(custom_script: str) -> tuple[str, str, str]:
    """Return ``(completionMarker, replacementAnchor, state_dir)``.

    A current generated launcher assigns the marker, state directory, and
    attempt token as string literals before any remote action. A round-7
    launcher assigns only the marker and token; its state directory is the
    historical ``os.path.dirname(marker)``. Parsing those assignments binds the
    consumer to the actual script text it will send; the shell command and
    configuration are not executed locally.
    """
    marker, state_dir, anchor, _assignment_node = _attempt_contract_node(custom_script)
    return marker, anchor, state_dir


def materialize_customscript_attempt(
    custom_script: str,
    *,
    attempt_token: str | None = None,
) -> tuple[str, str, str]:
    """Replace the bundle anchor with one fresh launch-attempt identity.

    ``attempt_token`` is an optional caller-minted 32-hex token. Omitting it
    mints one here. The bundle's ``attemptToken`` is only the replacement
    anchor and is never the identity a consumer validates.
    """
    marker, _state_dir, _anchor, assignment_node = _attempt_contract_node(custom_script)
    token = mint_attempt_token() if attempt_token is None else _validate_attempt_token(
        attempt_token
    )
    if token == ATTEMPT_TOKEN_PLACEHOLDER:
        raise ValueError("attempt_token must be minted, not the bundle placeholder")
    source = _launcher_source_from_command(custom_script)
    # The AST contract parser already proves there is exactly one executable
    # attempt_token assignment. Replacing its exact node range ignores comments
    # and strings that happen to contain the old assignment text; the previous
    # string-count check treated those as competing assignments and could
    # approve a rewrite that left the executable identity unchanged.
    start, end = _ast_node_offsets(source, assignment_node)
    replacement = f"attempt_token = {token!r}"
    encoded = source.encode("utf-8")
    new_launcher_source = (
        encoded[:start] + replacement.encode("utf-8") + encoded[end:]
    ).decode("utf-8")
    old_source_token = shlex.quote(source)
    if custom_script.count(old_source_token) != 1:
        raise ValueError("customScript's generated launcher source is not unique")
    new_source = custom_script.replace(
        old_source_token, shlex.quote(new_launcher_source)
    )
    if customscript_attempt_contract(new_source)[1] != token:
        raise ValueError(
            "materialized launcher did not adopt the requested attempt token"
        )
    return new_source, marker, token


def validate_repo_commit(value: str | None) -> str | None:
    """Return the normalised (lower-case) full commit SHA, or None when unpinned."""
    if value is None:
        return None
    commit = str(value).strip()
    if not re.fullmatch(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?", commit):
        raise ValueError("repo_commit must be a full 40- or 64-hex-digit commit SHA")
    return commit.lower()


def redact_url(url: str) -> str:
    """Return `url` with any userinfo (user, user:token) removed, for DISPLAY only.

    A repo URL such as https://user:TOKEN@host/x.git passes `_validate_source`;
    printing it would leak the credential into logs and terminals. The real URL
    is still used for the fetch and `git ls-remote`.
    """
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        if "@" not in parts.netloc:
            return url
        if ":" in host:  # IPv6 literal
            host = f"[{host}]"
        netloc = f"{host}:{parts.port}" if parts.port else host
    except ValueError:
        return "<unparseable url redacted>"
    return urllib.parse.urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def _bootstrap_launcher_source(
    bootstrap_url: str,
    completion_marker: str,
    state_dir: str,
    attempt_token: str,
    *,
    completed_install_marker: str = INSTALL_COMPLETE_MARKER,
) -> str:
    """Return a Python launcher that downloads and executes the bootstrap.

    Keep download errors concise and nonzero; unlike a shell pipeline, Python
    propagates the fetch failure instead of returning the last command's status.
    This launcher is the advertised customScript's outermost layer: it clears
    stale completion evidence before the download and writes the replacement
    marker, containing this launch's attempt token, only after the bootstrap
    exits successfully. A completed install keeps its stage-one marker. The
    launcher also preserves it for state that the installer's StateStore would
    refuse; only a valid, accepted, unfinished manifest clears that marker. No
    outer process remains to do fallible work after the success-marker write
    except raising its final exit status. ``state_dir`` is an explicit input so
    the state-relative installer evidence stays with the selected OS state even
    though the advertised completion marker is fixed outside it.
    """
    return (
        # LT-F-r1002-03: first action, before the download can fail.
        "import glob, json, os, sys\n"
        "for _p in glob.glob('/root/custom_script*'):\n"
        "    try:\n"
        "        if os.path.isfile(_p) and not os.path.islink(_p):\n"
        "            os.chmod(_p, 0o600)\n"
        "    except OSError:\n"
        "        pass\n"
        f"marker = {completion_marker!r}\n"
        f"state_dir = {state_dir!r}\n"
        f"attempt_token = {attempt_token!r}\n"
        f"if attempt_token == {ATTEMPT_TOKEN_PLACEHOLDER!r}:\n"
        "    print(\n"
        "        'debian-install-v2: completion token template was launched without materialization',\n"
        "        file=sys.stderr,\n"
        "    )\n"
        "    raise SystemExit(1)\n"
        "try:\n"
        "    os.unlink(marker)\n"
        "except FileNotFoundError:\n"
        "    pass\n"
        "except OSError as exc:\n"
        "    print(\n"
        "        f'debian-install-v2: could not clear stale customScript marker: {exc}',\n"
        "        file=sys.stderr,\n"
        "    )\n"
        "    raise SystemExit(1)\n"
        f"stage1_marker = os.path.join(state_dir, {STAGE1_COMPLETE_MARKER!r})\n"
        "state_path = os.path.join(state_dir, 'state.json')\n"
        "stage2_done = os.path.join(state_dir, 'stage2_done')\n"
        f"sentinel = os.path.join(state_dir, {STAGE2_INSTALLER_COMPLETE_SENTINEL!r})\n"
        f"fixed_complete = {completed_install_marker!r}\n"
        "def _stage1_is_completed_install_evidence():\n"
        "    if any(os.path.lexists(path) for path in (fixed_complete, stage2_done, sentinel)):\n"
        "        return True\n"
        "    try:\n"
        "        os.lstat(state_path)\n"
        "    except FileNotFoundError:\n"
        "        return False\n"
        "    except OSError:\n"
        "        return True\n"
        "    try:\n"
        "        with open(state_path, encoding='utf-8') as handle:\n"
        "            state = json.load(handle)\n"
        "    except (OSError, UnicodeError, ValueError):\n"
        "        return True\n"
        "    # Mirror StateStore.load: every manifest it would refuse is completed-\n"
        "    # install evidence here, so a refusal cannot lose stage1_done.\n"
        "    if not isinstance(state, dict):\n"
        "        return True\n"
        "    if state.get('schema_version') != 1 or not isinstance(state.get('config'), dict):\n"
        "        return True\n"
        "    if 'steps' in state and not isinstance(state['steps'], dict):\n"
        "        return True\n"
        "    return state.get('phase') == 'done' or state.get('status') == 'success'\n"
        "if not _stage1_is_completed_install_evidence():\n"
        "    try:\n"
        "        os.unlink(stage1_marker)\n"
        "    except FileNotFoundError:\n"
        "        pass\n"
        "    except OSError as exc:\n"
        "        print(\n"
        "            f'debian-install-v2: could not clear stale stage-one marker: {exc}',\n"
        "            file=sys.stderr,\n"
        "        )\n"
        "        raise SystemExit(1)\n"
        "def _write_completion_marker():\n"
        "    try:\n"
        "        os.makedirs(os.path.dirname(marker), exist_ok=True)\n"
        "    except OSError as exc:\n"
        "        print(\n"
        "            f'debian-install-v2: could not create completion marker directory: {exc}',\n"
        "            file=sys.stderr,\n"
        "        )\n"
        "        return False\n"
        "    temporary = marker + f'.tmp-{os.getpid()}'\n"
        "    try:\n"
        "        os.unlink(temporary)\n"
        "    except FileNotFoundError:\n"
        "        pass\n"
        "    except OSError as exc:\n"
        "        print(\n"
        "            f'debian-install-v2: could not clear temporary completion marker: {exc}',\n"
        "            file=sys.stderr,\n"
        "        )\n"
        "        return False\n"
        "    try:\n"
        "        fd = os.open(temporary, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)\n"
        "    except OSError as exc:\n"
        "        print(\n"
        "            f'debian-install-v2: could not write completion marker: {exc}',\n"
        "            file=sys.stderr,\n"
        "        )\n"
        "        return False\n"
        "    try:\n"
        "        view = memoryview((attempt_token + '\\n').encode('utf-8'))\n"
        "        while view:\n"
        "            written = os.write(fd, view)\n"
        "            if written <= 0:\n"
        "                raise OSError('completion marker write made no progress')\n"
        "            view = view[written:]\n"
        "        os.fsync(fd)\n"
        "    except OSError as exc:\n"
        "        try:\n"
        "            os.close(fd)\n"
        "        except OSError:\n"
        "            pass\n"
        "        try:\n"
        "            os.unlink(temporary)\n"
        "        except OSError:\n"
        "            pass\n"
        "        print(\n"
        "            f'debian-install-v2: could not complete completion marker: {exc}',\n"
        "            file=sys.stderr,\n"
        "        )\n"
        "        return False\n"
        "    try:\n"
        "        os.close(fd)\n"
        "    except OSError as exc:\n"
        "        try:\n"
        "            os.unlink(temporary)\n"
        "        except OSError:\n"
        "            pass\n"
        "        print(\n"
        "            f'debian-install-v2: could not close completion marker: {exc}',\n"
        "            file=sys.stderr,\n"
        "        )\n"
        "        return False\n"
        "    try:\n"
        "        os.replace(temporary, marker)\n"
        "    except OSError as exc:\n"
        "        try:\n"
        "            os.unlink(temporary)\n"
        "        except OSError:\n"
        "            pass\n"
        "        print(\n"
        "            f'debian-install-v2: could not publish completion marker: {exc}',\n"
        "            file=sys.stderr,\n"
        "        )\n"
        "        return False\n"
        "    return True\n"
        "import urllib.request\n"
        f"url = {bootstrap_url!r}\n"
        "try:\n"
        "    with urllib.request.urlopen(url, timeout=60) as response:\n"
        "        source = response.read()\n"
        "    if not source.strip():\n"
        "        raise ValueError('downloaded bootstrap source was empty')\n"
        "except Exception as exc:\n"
        "    print(\n"
        "        f'debian-install-v2: bootstrap download failed: {exc}',\n"
        "        file=sys.stderr,\n"
        "    )\n"
        "    raise SystemExit(1)\n"
        "namespace = {'__name__': '__main__', '__file__': url}\n"
        "try:\n"
        "    exec(compile(source, url, 'exec'), namespace)\n"
        "except SystemExit as exc:\n"
        "    exit_code = exc.code\n"
        "    if exit_code not in (None, 0):\n"
        "        raise\n"
        "else:\n"
        "    exit_code = 0\n"
        "if not _write_completion_marker():\n"
        "    raise SystemExit(1)\n"
        "raise SystemExit(exit_code)\n"
    )


def resolve_bootstrap_url(
    *,
    repo_url: str = REPO_URL_DEFAULT,
    repo_branch: str = REPO_BRANCH_DEFAULT,
    bootstrap_url: str | None = None,
    repo_commit: str | None = None,
) -> str:
    """Resolve a real bootstrap URL; custom repositories must supply one.

    With ``repo_commit`` the default URL names the commit instead of the branch,
    so the first script the host executes is the reviewed one even if the branch
    moves after the bundle was reviewed.
    """
    repo_url = _validate_source(repo_url, "repo_url").rstrip("/")
    repo_branch = _validate_source(repo_branch, "repo_branch", url=False)
    repo_commit = validate_repo_commit(repo_commit)
    if bootstrap_url:
        return _validate_source(bootstrap_url, "bootstrap_url")
    if repo_url != REPO_URL_DEFAULT:
        raise ValueError(
            "bootstrap_url is required when repo_url is not the canonical vbpub repository"
        )
    return BOOTSTRAP_URL_TEMPLATE.format(
        branch=urllib.parse.quote(repo_commit or repo_branch, safe="/")
    )


def build_customscript_bundle(
    config: Config,
    *,
    repo_url: str | None = None,
    repo_branch: str | None = None,
    bootstrap_url: str | None = None,
    controller_ssh_placeholder: bool = False,
    repo_commit: str | None = None,
    attempt_token: str | None = None,
) -> dict[str, Any]:
    """Return validated v2 settings and a materializable cloud-init command.

    ``attemptToken`` is a launch-time replacement anchor, not the identity of
    an attempt. Before each submission a consumer must call
    :func:`materialize_customscript_attempt`, which mints a fresh 32-hex token
    and replaces this anchor in the launcher. The launcher writes that fresh
    token into the fixed ``completionMarker`` path only after the outermost
    bootstrap exits successfully. The marker is outside the configured
    ``state_dir``; the launcher receives ``state_dir`` separately for the
    in-guest installer evidence. ``completionMarker`` therefore proves the
    advertised customScript with that attempt's token finished successfully,
    but proves nothing about stage one or stage two. The separate in-guest
    ``stage1_done`` file remains the stage-two unit's resume condition and may
    be written before the outer process returns.

    ``repo_commit`` pins the exact commit the host runs: the bootstrap URL names
    it and ``REPO_COMMIT`` makes bootstrap-remote.py fetch and verify that commit
    instead of whatever the branch points to at boot time.
    """
    validate_config(config)
    if repo_url is None:
        repo_url = REPO_URL_DEFAULT
    if repo_branch is None:
        repo_branch = REPO_BRANCH_DEFAULT
    repo_url = _validate_source(repo_url, "repo_url").rstrip("/")
    repo_branch = _validate_source(repo_branch, "repo_branch", url=False)
    repo_commit = validate_repo_commit(repo_commit)
    attempt_token = _validate_attempt_token(attempt_token)
    remote_url = resolve_bootstrap_url(
        repo_url=repo_url,
        repo_branch=repo_branch,
        bootstrap_url=bootstrap_url,
        repo_commit=repo_commit,
    )

    config_data = asdict(config)
    if controller_ssh_placeholder:
        if config_data.get("controller_ssh_pubkey"):
            raise ValueError(
                "controller_ssh_pubkey must be empty when using "
                "--controller-ssh-placeholder"
            )
        config_data["controller_ssh_pubkey"] = CONTROLLER_SSH_PUBKEY_MARKER
    elif config.retain_controller_ssh_key and not config.controller_ssh_pubkey.strip():
        # LT recipe hazard: retention was requested but the script would carry no
        # key (and no marker for the provider to fill), so it could never install
        # one -- the host would be unreachable. There is no legitimate no-key use
        # of retain_controller_ssh_key=true, so no opt-out flag exists.
        raise ValueError(
            "retain_controller_ssh_key is true but no controller key is available: "
            "pass --controller-ssh-placeholder (the provider tool substitutes the key) "
            "or set controller_ssh_pubkey in the config; this script could never "
            "install a key"
        )

    config_json = json.dumps(config_data, sort_keys=True, separators=(",", ":"))
    completion_marker = CUSTOMSCRIPT_COMPLETE_MARKER_PATH
    env_parts = [
        "DR_STATE=none",
        f"REPO_URL={shlex.quote(repo_url)}",
        f"REPO_BRANCH={shlex.quote(repo_branch)}",
        *([f"REPO_COMMIT={repo_commit}"] if repo_commit else []),
        f"VBPUB_CONFIG_EXTRA_JSON={shlex.quote(config_json)}",
    ]
    custom_script = " ".join(
        (
            *env_parts,
            "python3",
            "-c",
            shlex.quote(_bootstrap_launcher_source(
                remote_url, completion_marker, config.state_dir, attempt_token,
            )),
        )
    )
    return {
        "config": config_data,
        "customScript": custom_script,
        "completionMarker": completion_marker,
        "attemptToken": attempt_token,
    }


def _git_output(argv: list[str], cwd: str | None = None) -> str:
    """Best-effort git call: stdout stripped, or "" on any failure."""
    try:
        completed = subprocess.run(
            ["git", *argv], cwd=cwd, capture_output=True, text=True, timeout=20, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout.strip() if completed.returncode == 0 else ""


def describe_fetch_source(
    repo_url: str,
    repo_branch: str,
    *,
    checkout_dir: str | None = None,
    git=None,
    repo_commit: str | None = None,
) -> tuple[list[str], list[str]]:
    """Describe what the host will fetch, as (info lines, warning lines).

    The recipe hazard (LT-05 attempt 1): the default branch is `main`, so a
    bundle built from a feature-branch checkout silently made the host run OLD
    code. This reports the branch and the commit that branch resolves to on the
    remote, and warns loudly when the local checkout is on another branch.
    It never changes the default and never fails the build (git/network
    problems only degrade the message).
    """
    if git is None:
        git = _git_output  # looked up at call time so tests can stub it
    info: list[str] = []
    warnings: list[str] = []
    remote = git(["ls-remote", repo_url, f"refs/heads/{repo_branch}"])
    remote_commit = remote.split()[0] if remote else ""
    info.append(
        f"the host will fetch branch '{repo_branch}' of {redact_url(repo_url)}, commit "
        + (remote_commit if remote_commit else "(unresolved: could not query the remote)")
    )
    if repo_commit:
        info.append(
            f"the bundle pins commit {repo_commit}: the host runs exactly that commit "
            f"even if branch '{repo_branch}' moves"
        )
        if remote_commit and remote_commit != repo_commit:
            warnings.append(
                f"WARNING: pinned commit {repo_commit[:12]} is not the current head "
                f"of '{repo_branch}' ({remote_commit[:12]})."
            )
    local_branch = git(["rev-parse", "--abbrev-ref", "HEAD"], checkout_dir)
    local_commit = git(["rev-parse", "HEAD"], checkout_dir)
    # A detached HEAD reports the literal "HEAD": it is not a branch, so only the
    # commit comparison below applies.
    if local_branch and local_branch != "HEAD" and local_branch != repo_branch:
        warnings.append(
            f"WARNING: the local checkout is on branch '{local_branch}' ({local_commit[:12]}) "
            f"but the host will fetch '{repo_branch}'. Code on '{local_branch}' will NOT run "
            f"on the host unless you pass --repo-branch {local_branch}."
        )
    elif local_commit and remote_commit and local_commit != remote_commit:
        warnings.append(
            f"WARNING: local HEAD {local_commit[:12]} differs from the remote '{repo_branch}' "
            f"commit {remote_commit[:12]}: unpushed or stale; the host fetches the remote one."
        )
    return info, warnings
