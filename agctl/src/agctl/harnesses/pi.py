"""The Pi adapter: argv translation, credential-home data, flags, readiness, resume/exit.

It translates a `LaunchSpec` over the existing `scripts/controller/pi-rpc-driver.py` control
directory protocol. The credential arrives as DATA from the account registry's reference
(`Credential.home` / `key_var` / `env_file` / `credential_file`); no naming-convention
derivation and no credential material ever reaches an argv or a store record.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Mapping

from .. import creds, pi as pi_readiness
from ..config import ConfigError
from ..controller.lifecycle import Credential, LaunchSpec
from . import Adapter

ADAPTER = Adapter(
    "pi",
    {
        name: True
        for name in ("launch", "steer", "state", "abort", "resume", "readiness", "compact")
    },
    supported=True,
)


def provider_token(credential: Credential) -> str:
    """Pi's provider token, translated from DECLARED registry facts only.

    A subscription account (a declared `home`) uses the account's own provider id, because
    pi selects the account by its agent directory. A key account spells
    `<provider>_<last key_var component, lowercased>` (measured: `OPENDESIGN_API_KEY_VOLKER`
    is `opendesign_volker`).
    """

    if credential.home is not None:
        return credential.provider
    if credential.key_var is None:
        raise ConfigError(
            f"account {credential.account!r} declares neither a credential home nor a key_var"
        )
    return f"{credential.provider}_{credential.key_var.split('_')[-1].lower()}"


def environment(credential: Credential, base: Mapping[str, str]) -> dict[str, str]:
    """The child's environment DATA: never mutates `base`, never carries the key in argv.

    A subscription account sets `PI_CODING_AGENT_DIR` to its declared home (AGC-8's measured
    method: HOME is never rewritten). A key account resolves its key_var and sets it;
    the VALUE never enters the handle record or any argv.
    """

    env = dict(base)
    if credential.home is not None:
        env["PI_CODING_AGENT_DIR"] = credential.home
        return env
    if credential.key_var is None:
        raise ConfigError(
            f"account {credential.account!r} declares no credential source for pi"
        )
    env_file = Path(credential.env_file) if credential.env_file is not None else None
    env[credential.key_var] = creds.resolve(credential.key_var, env_file, env=base)
    return env


def child_argv(
    spec: LaunchSpec,
    *,
    pi_bin: str = "pi",
    session_id: str | None = None,
    session_dir: str | None = None,
) -> list[str]:
    """The native pi argv for this spec; review/implementer effort reaches the child."""

    argv = [
        pi_bin,
        "--mode",
        "rpc",
        "--provider",
        provider_token(spec.credential),
        "--model",
        spec.model,
        "--thinking",
        spec.effort,
    ]
    if session_dir is not None:
        argv += ["--session-dir", session_dir]
    effective_session = session_id if session_id is not None else spec.conversation
    if effective_session is not None:
        argv += ["--session", effective_session]
    return argv


def driver_argv(
    *,
    driver: str,
    python: str,
    runs_dir: str,
    run: str,
    prompt: str,
    spec: LaunchSpec,
    pi_bin: str = "pi",
    session_dir: str | None = None,
) -> list[str]:
    """Wrap the pi argv in the existing rpc driver (it owns stdin/steer/state/abort)."""

    return [
        python,
        "-I",
        driver,
        "run",
        "--run",
        run,
        "--runs-dir",
        runs_dir,
        "--prompt",
        prompt,
        "--",
        *child_argv(spec, pi_bin=pi_bin, session_dir=session_dir),
    ]


def send_argv(
    *, driver: str, python: str, runs_dir: str, run: str, action: str, sender: str, wait: int
) -> list[str]:
    """The driver's `send` form: queues one action and waits for its result receipt."""

    return [
        python,
        "-I",
        driver,
        "send",
        "--runs-dir",
        runs_dir,
        "--run",
        run,
        "--action",
        action,
        "--from",
        sender,
        "--wait",
        str(wait),
    ]


def readiness(spec: LaunchSpec, *, env: Mapping[str, str], account=None, run=None):
    """Observe the account's readiness; a key account is judged on its resolved key."""

    if account is None:
        raise ConfigError(
            "pi readiness needs the account record; the spec carries only a reference"
        )
    if spec.credential.home is not None:
        return pi_readiness.check(
            account, provider=provider_token(spec.credential), env=env, run=run
        )
    from ..accounts import credential_state

    state = credential_state(account, env)
    status = pi_readiness.READY if state["state"] == "ready" else pi_readiness.NOT_CONFIGURED
    detail = state["reason"] if status != pi_readiness.READY else None
    return pi_readiness.Readiness(
        account=account.label,
        status=status,
        auth_type="api-key" if status == pi_readiness.READY else None,
        detail=detail,
        agent_dir=None,
    )


def resume_argv(spec: LaunchSpec, *, conversation: str, **kwargs) -> list[str]:
    """Resume argv: the same child argv bound to the handle's conversation id."""

    return child_argv(spec, session_id=conversation, **kwargs)


def exit_action() -> str:
    """Pi exits the documented way: the controller asks for `abort` through the driver."""

    return "abort"


# --- native compaction operation (review step 5) --------------------------------------------
COMPACT_HELPER = "pi-compact-resume.sh"
# The pi TUI busy markers (pi-resume-lib.sh PI_BUSY_MARKERS) and the footer count regex.
_PI_BUSY_MARKERS = ("Working", "Compacting", "Retrying (", "Summarizing branch")
_PI_FOOTER_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?%|\?)/([0-9]+)k")


def compact_argv(helper: str, *, pane: str, guidance: str, prompt: str, log: str) -> list[str]:
    """The Pi helper argv, same contract as the Claude one (`h-claude-compact.sh` parity)."""

    return [helper, pane, guidance, prompt, log]


def compact_preflight(ctl, pane: str, *, capture=None):
    """Pi's idle-pane preflight: a `%N` pane whose footer reads NN.N%/NNNk and is not busy."""

    if not pane.startswith("%"):
        raise ctl.Refusal(f"{pane!r} is not a tmux pane id (expected %N); a session name is not a pane")
    text = ctl.tmux("capture-pane", "-p", "-t", pane) if capture is None else capture(pane)
    lines = [line for line in text.splitlines() if line.strip()]
    footer = "\n".join(lines[-8:])
    busy = next((marker for marker in _PI_BUSY_MARKERS if marker in footer), None)
    match = None
    for line in lines[-8:]:
        found = _PI_FOOTER_RE.search(line)
        if found:
            match = found
            break
    if match is None:
        raise ctl.Refusal(
            f"pane {pane} is not a pi session at an idle footer (no NN.N%/NNNk footer captured); "
            "refusing to type into an unrecognised pane",
            exit_code=3,
        )
    percent = match.group(1)
    if busy is not None or percent == "?" or percent == "0.0%":
        reason = f"busy ({busy})" if busy else (
            "an unknown percentage" if percent == "?" else "a fresh zero session (0.0%)"
        )
        raise ctl.Refusal(
            f"pane {pane} is not ready for compaction: {reason}; refusing to type into it",
            exit_code=3,
        )
    return {
        "pane": pane,
        "ready": True,
        "before_percent": float(percent.rstrip("%")),
        "footer": match.group(0),
    }


def compact_confirmed(context: Mapping[str, object]) -> dict[str, object]:
    """Whether Pi's native compaction RESET was confirmed, never read from acceptance alone.

    The helper's own exit status is the first receipt: 0 means it observed a footer drop (or a
    visible idle-after-compaction) and sent the resume prompt; 9 is its documented FALLBACK
    (resume prompt sent WITHOUT a confirmed compaction); 4/8 mean unconfirmed. When the caller
    supplies the footer percentages and the helper's drop thresholds, the drop is checked too,
    and when a fill reading and its threshold are supplied, a fill not below the threshold is
    an ineffective reset even when the helper exited 0.
    """

    exit_code = context.get("exit_code")
    if exit_code == 9:
        return {
            "confirmed": False,
            "fallback": True,
            "detail": "the pi helper sent the resume prompt through its UNCONFIRMED fallback (exit 9)",
        }
    if exit_code != 0:
        return {
            "confirmed": False,
            "fallback": False,
            "detail": f"the pi helper did not confirm a compaction (exit {exit_code!r})",
        }
    fill = context.get("fill_tokens")
    threshold = context.get("fill_threshold")
    if fill is not None and threshold is not None:
        if isinstance(fill, bool) or isinstance(threshold, bool) or not isinstance(fill, int) \
                or not isinstance(threshold, int):
            raise ConfigError("fill_tokens and fill_threshold must be integers")
        if fill >= threshold:
            return {
                "confirmed": False,
                "fallback": False,
                "detail": f"the fill {fill} was not measured below the threshold {threshold}",
            }
    before = context.get("before_percent")
    after = context.get("after_percent")
    min_drop = context.get("min_drop")
    ratio = context.get("ratio")
    if before is not None and after is not None and min_drop is not None and ratio is not None:
        dropped = (
            float(before) - float(after) >= float(min_drop)
            or float(after) <= float(before) * float(ratio) / 100.0
        )
        if not dropped:
            return {
                "confirmed": False,
                "fallback": False,
                "detail": f"the footer percent did not drop ({before}% -> {after}%)",
            }
        return {
            "confirmed": True,
            "fallback": False,
            "detail": f"the footer percent dropped ({before}% -> {after}%)",
        }
    return {
        "confirmed": True,
        "fallback": False,
        "detail": "confirmed by the helper's exit status (resume prompt sent after a confirmed drop)",
    }
