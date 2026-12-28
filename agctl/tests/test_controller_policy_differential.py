"""Differential check: the Node mirror (`scripts/controller/context-policy.mjs`) vs the Python
shared context policy (`agctl.controller.context_policy` / `agctl.controller.orientation`).

The same canonical events are fed through both evaluators (the Claude hook observation shape and
the Pi extension observation shape); every decision, the legacy policy document and the shared
wording helpers must be identical. Node is spawned the same way
`test_controller_config_differential.py` spawns it: `node --input-type=module -e <code>
<module>` with a clean HOME/XDG so no host controller.toml decides the comparison.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from agctl import controller_config as cc
from agctl.controller import context_policy as cp
from agctl.controller import orientation as o

REPO = Path(__file__).resolve().parents[2]
CONTROLLER_DIR = REPO / "scripts" / "controller"
MIRROR = CONTROLLER_DIR / "context-policy.mjs"

_NODE_PROBE = (
    "import { pathToFileURL } from 'node:url';\n"
    "const mod = await import(pathToFileURL(process.argv[1]).href);\n"
    "let input = '';\n"
    "for await (const chunk of process.stdin) input += chunk;\n"
    "const req = JSON.parse(input);\n"
    "const out = {};\n"
    "if (req.policy) {\n"
    "  const policy = mod.legacyPolicy({ env: req.env ?? {} });\n"
    "  out.policy = policy;\n"
    "  if (req.steps) {\n"
    "    const engine = new mod.PolicyEngine({ policy: req.suppliedPolicy ?? policy });\n"
    "    out.decisions = req.steps.map(([adapter, obs]) => engine.decision(adapter, obs));\n"
    "  }\n"
    "}\n"
    "if (req.growth) out.growth = req.growth.map((args) => mod.growthNote(...args));\n"
    "if (req.spawned) out.spawned = req.spawned.map((args) => mod.spawnedAdvice(...args));\n"
    "out.weigh = mod.WEIGH;\n"
    "out.forward = mod.FORWARD_HANDOFF_PATH;\n"
    "process.stdout.write(JSON.stringify(out));\n"
)


def _node_env(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    home.mkdir(exist_ok=True)
    xdg.mkdir(exist_ok=True)
    return {"HOME": str(home), "XDG_CONFIG_HOME": str(xdg), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}


def _node(request: dict, tmp_path: Path) -> dict:
    assert shutil.which("node"), "node is required for the Node mirror differential (tester-unified ships it)"
    done = subprocess.run(
        ["node", "--input-type=module", "-e", _NODE_PROBE, str(MIRROR)],
        input=json.dumps(request),
        env=_node_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _python_policy(tmp_path: Path) -> dict:
    snap = cc.snapshot(env={"HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(tmp_path / "xdg")},
                       base=tmp_path, warn=lambda _m: None)
    return cp.legacy_policy(snap)


def _controller_ladder_steps(adapter: str) -> list[tuple[str, dict]]:
    """Threshold boundaries, grace exhaustion and reset, through one adapter's observation shape."""

    def obs(seq, kind, **values):
        if adapter == "claude-hook":
            base = {"session_id": "s", "seq": seq, "kind": kind, "ladder": "controller"}
            if "tokens" in values:
                base["fill"] = values.pop("tokens")
            return base | values
        base = {"sessionId": "s", "seq": seq, "type": kind, "ladder": "controller"}
        if "tokens" in values:
            base["tokens"] = values.pop("tokens")
        return base | values

    steps = [(adapter, obs(0, "startup", role="controller", model="m"))]
    for seq, tokens in enumerate((199999, 200000, 249999, 250000, 299999, 300000), start=1):
        steps.append((adapter, obs(seq, "request_usage", tokens=tokens)))
    seq = 10
    for _ in range(15):
        steps.append((adapter, obs(seq, "tool_call", tokens=300000)))
        seq += 1
    steps.append((adapter, obs(seq, "tool_call", tokens=300000)))
    seq += 1
    steps.append((adapter, obs(seq, "tool_call", tokens=300000, handover=True)))
    seq += 1
    steps.append((adapter, obs(seq, "tool_call", tokens=299999)))
    seq += 1
    steps.append((adapter, obs(seq, "tool_call", tokens=300000)))
    seq += 1
    steps.append((adapter, obs(seq, "compaction", tokens=300000)))
    seq += 1
    steps.append((adapter, obs(seq, "tool_call", tokens=300000)))
    steps.append((adapter, obs(seq + 1, "request_usage", tokens=300000)))
    return steps


@pytest.mark.parametrize("adapter", ["claude-hook", "pi-extension"])
def test_the_node_mirror_agrees_with_the_python_controller_ladder(adapter, tmp_path):
    steps = _controller_ladder_steps(adapter)
    policy = _python_policy(tmp_path)
    engine = cp.PolicyEngine(policy)
    py = [engine.decision(a, obs) for a, obs in steps]
    node = _node({"policy": True, "steps": steps}, tmp_path)
    assert node["policy"] == policy
    assert node["decisions"] == py


def test_the_node_mirror_agrees_with_the_python_worker_and_agent_ladders(tmp_path):
    policy = _python_policy(tmp_path)
    policy["worker"]["hard_grace_calls"] = 2
    policy["worker"]["hard_max_blocked"] = 1
    engine = cp.PolicyEngine(policy)
    steps = [
        ("pi-extension", {"sessionId": "w", "seq": 0, "type": "startup", "role": "controller", "model": "m", "ladder": "worker"}),
        ("pi-extension", {"sessionId": "w", "seq": 1, "type": "request_usage", "tokens": 1000}),
        ("pi-extension", {"sessionId": "w", "seq": 2, "type": "tool_call", "tokens": 220000}),
        ("pi-extension", {"sessionId": "w", "seq": 3, "type": "request_usage", "tokens": 252000}),
        ("pi-extension", {"sessionId": "w", "seq": 4, "type": "tool_call", "tokens": 252000, "yield_call": True}),
        ("pi-extension", {"sessionId": "w", "seq": 5, "type": "tool_call", "tokens": 252000}),
        ("pi-extension", {"sessionId": "w", "seq": 6, "type": "tool_call", "tokens": 252000}),
        ("pi-extension", {"sessionId": "w", "seq": 7, "type": "tool_call", "tokens": 252000}),
        ("pi-extension", {"sessionId": "w", "seq": 8, "type": "tool_call", "tokens": 1000}),
        ("pi-extension", {"sessionId": "w", "seq": 9, "type": "request_usage", "tokens": 1000, "contextWindow": 128000}),
        ("pi-extension", {"sessionId": "w", "seq": 10, "type": "compaction"}),
        ("pi-extension", {"sessionId": "w", "seq": 11, "type": "request_usage", "tokens": 1, "contextWindow": 60000}),
        ("pi-extension", {"sessionId": "w", "seq": 12, "type": "request_usage", "tokens": 1, "contextWindow": "x"}),
        ("pi-extension", {"sessionId": "a", "seq": 0, "type": "request_usage", "tokens": 199999, "ladder": "agent"}),
        ("pi-extension", {"sessionId": "a", "seq": 1, "type": "request_usage", "tokens": 200000, "ladder": "agent"}),
        ("pi-extension", {"sessionId": "a", "seq": 2, "type": "tool_call", "ladder": "agent"}),
        ("claude-hook", {"session_id": "c", "seq": 0, "kind": "request_usage", "fill": 200000, "ladder": "agent"}),
        ("claude-hook", {"session_id": "c", "seq": 1, "kind": "request_usage", "ladder": "agent"}),
    ]
    py = [engine.decision(a, obs) for a, obs in steps]
    node = _node({"policy": True, "steps": steps, "suppliedPolicy": policy}, tmp_path)
    assert node["decisions"] == py


def test_the_node_mirror_agrees_on_grace_zero_and_source(tmp_path):
    policy = _python_policy(tmp_path)
    policy["controller"]["force_grace_calls"] = 0
    engine = cp.PolicyEngine(policy)
    steps = [
        ("claude-hook", {"session_id": "s", "seq": 0, "kind": "tool_call", "fill": 300000, "ladder": "controller"}),
        ("claude-hook", {"session_id": "s", "seq": 1, "kind": "tool_call", "fill": 300000, "ladder": "controller"}),
    ]
    py = [engine.decision(a, obs) for a, obs in steps]
    assert py[0]["action"] == "deny"
    assert py[0]["source"]["origin"] == str(REPO / "agctl" / "src" / "agctl" / "controller.defaults.toml")
    node = _node({"policy": True, "steps": steps, "suppliedPolicy": policy}, tmp_path)
    assert node["decisions"] == py


def test_the_node_mirror_agrees_on_growth_note_and_spawned_advice(tmp_path):
    growth_args = [
        [150000, None, 20, 300000, "forced yield"],
        [150000, 0, 20, 300000, "forced yield"],
        [150000, 112000, 20, 300000, "forced yield"],
        [150000, 112000, 0, 300000, "forced yield"],
        [100000, 120000, 5, 300000, "forced yield"],
        [300000, 250000, 5, 300000, "forced yield"],
    ]
    spawned_args = [[None, 200000], [199999, 200000], [200000, 200000]]
    node = _node({"growth": growth_args, "spawned": spawned_args}, tmp_path)
    assert node["growth"] == [o.growth_note(*args) for args in growth_args]
    assert node["spawned"] == [o.spawned_advice(*args) for args in spawned_args]
    assert node["weigh"] == o.WEIGH
    assert node["forward"] == o.FORWARD_HANDOFF_PATH


def test_the_node_mirror_uses_env_overrides(tmp_path):
    """The mirror reads the same typed snapshot (E021_* env overrides included)."""
    node = _node({"policy": True, "env": {"E021_SOFT": "100000", "E021_HARD": "120000"}}, tmp_path)
    assert node["policy"]["worker"]["soft_tokens"] == 100000
    assert node["policy"]["worker"]["hard_tokens"] == 120000
    assert node["policy"]["source"]["context.worker.soft_tokens"] == "env:E021_SOFT"
