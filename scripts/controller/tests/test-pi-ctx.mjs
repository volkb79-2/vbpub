// Unit tests for pi-ctx-extension.js with a fake pi API.
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import extension, { createContextSignals, loadPolicy, snapshotPolicy, validatePolicy } from "../pi-ctx-extension.js";

// The shipped thresholds and texts come from the typed controller snapshot through the shared
// Node projection (the ONE evaluator, agctl.controller_config: wheel controller.defaults.toml <
// host controller.toml < caller env), never a literal here. `loadPolicy` stays for the negative
// fixtures below, which write a broken JSON policy to a temp file; the good policy is the snapshot's.
const shippedPolicy = (env = {}) => validatePolicy(snapshotPolicy(), env);
const PRIME = "/runs/demo.prime.md";

function harness({ env = {}, window = 328000 } = {}) {
  const handlers = {};
  const pi = { on: (name, handler) => { handlers[name] = handler; } };
  createContextSignals(pi, { policy: shippedPolicy(env), run: "demo", prime: PRIME });
  const state = { tokens: 0, window };
  const ctx = { cwd: "/work", getContextUsage: () => ({ tokens: state.tokens, contextWindow: state.window }) };
  const original = { type: "text", text: "tool output" };
  const result = (tokens, extra = {}) => {
    state.tokens = tokens;
    const patch = handlers.tool_result({ toolName: "bash", content: [original], ...extra }, ctx);
    if (patch === undefined) return null;
    assert.equal(patch.content[0], original, "the tool's own output is kept first");
    assert.equal(patch.content.length, 2);
    return patch.content[1].text;
  };
  const call = (tokens, toolName, input) => {
    state.tokens = tokens;
    return handlers.tool_call({ toolName, input }, ctx);
  };
  return { handlers, state, result, call };
}

test("the first result and each growth step carry one status note", () => {
  const h = harness();
  assert.match(h.result(24000), /24k of 328k used .*from 220k, forced at 252k/);
  assert.equal(h.result(26000), null);
  assert.equal(h.result(39999), null);
  assert.match(h.result(40000), /40k of 328k/);
});

test("crossing soft gives the full instruction once, then short repeats per step", () => {
  const h = harness();
  // The committed policy's soft threshold is 220k (operator 2026-12-05: an early
  // yield is a loss for deepseek, see agctl/docs/CONTEXT-ECONOMICS.md). This test
  // pins the BEHAVIOUR at whatever the shipped policy says, so it moves with the
  // policy -- a test that kept the old 120k would pass for a policy nobody ships.
  h.result(219000);
  const first = h.result(220000);
  assert.match(first, /past the soft threshold of 220k/);
  assert.ok(first.includes(PRIME));
  assert.match(first, /YIELD run=demo gauge=220k/);
  assert.doesNotMatch(first, /\{[a-z]+\}/);
  assert.equal(h.result(221000), null);
  assert.match(h.result(240000), /240k of 328k used, past 220k/);
});

test("nothing is blocked below the hard limit", () => {
  const h = harness();
  for (let i = 0; i < 30; i += 1) assert.equal(h.call(219999, "bash", { command: "make" }), undefined);
});

test("at the hard limit a grace runs out, then only the yield calls work", () => {
  const h = harness();
  assert.match(h.result(252000), /forced yield.*8 tool calls left/s);
  for (let i = 0; i < 8; i += 1) assert.equal(h.call(253000, "bash", { command: "git commit -m x" }), undefined);
  const refused = h.call(254000, "bash", { command: "git commit -m x" });
  assert.equal(refused.block, true);
  assert.equal(refused.terminate, false);
  assert.ok(refused.reason.includes(PRIME));
  for (const [tool, input] of [
    ["write", { path: PRIME, content: "x" }],
    ["edit", { path: "../runs/demo.prime.md" }],
    ["read", { path: PRIME }],
    ["bash", { command: "git status --short" }],
    ["bash", { command: "git log --oneline -5" }],
    ["bash", { command: "git rev-parse HEAD" }],
    ["bash", { command: `wc -c ${PRIME}` }],
  ]) assert.equal(h.call(252000, tool, input), undefined, `${tool} ${JSON.stringify(input)}`);
  for (const [tool, input] of [
    ["write", { path: "/work/src/a.js" }],
    ["read", { path: "/work/src/a.js" }],
    ["grep", { pattern: "x" }],
    ["bash", { command: "git status; rm -r src" }],
    ["bash", { command: "git status && make" }],
    ["bash", { command: "git status\nmake" }],
    ["bash", { command: "git diff --output=src/a.js" }],
    ["bash", { command: "git log > src/a.js" }],
    ["bash", { command: "git commit -m x" }],
  ]) assert.equal(h.call(252000, tool, input)?.block, true, `${tool} ${JSON.stringify(input)}`);
});

test("the long block reason is given once", () => {
  const h = harness();
  for (let i = 0; i < 8; i += 1) h.call(260000, "bash", { command: "make" });
  const first = h.call(260000, "bash", { command: "make" }).reason;
  const second = h.call(260000, "bash", { command: "make" }).reason;
  assert.match(first, /^\[context\] Blocked.*## 7 Next 3 actions/s);
  assert.match(second, /^\[context\] Blocked/);
  assert.ok(second.includes(PRIME));
  assert.ok(second.length < first.length / 2);
});

test("a run that keeps calling blocked tools is ended", () => {
  const h = harness();
  for (let i = 0; i < 8; i += 1) h.call(260000, "bash", { command: "make" });
  for (let i = 0; i < 8; i += 1) assert.equal(h.call(260000, "bash", { command: "make" }).terminate, false);
  assert.equal(h.call(260000, "bash", { command: "make" }).terminate, true);
});

test("the forced state stays when the reported size falls", () => {
  const h = harness();
  for (let i = 0; i < 9; i += 1) h.call(252000, "bash", { command: "make" });
  assert.equal(h.call(1000, "bash", { command: "make" }).block, true);
});

test("a small window moves both limits below its end", () => {
  const h = harness({ window: 128000 });
  assert.match(h.result(88000), /forced yield/);
});

test("threshold compaction is cancelled only after the yield instruction", () => {
  const h = harness();
  h.result(200000);
  assert.equal(h.handlers.session_before_compact({ reason: "threshold" }), undefined);
  h.result(252000);
  assert.deepEqual(h.handlers.session_before_compact({ reason: "threshold" }), { cancel: true });
  assert.equal(h.handlers.session_before_compact({ reason: "overflow" }), undefined);
  h.handlers.session_compact({ reason: "overflow" });
  assert.match(h.result(30000), /compacted.*forced yield/s);
  for (let i = 0; i < 8; i += 1) h.call(30000, "bash", { command: "make" });
  assert.equal(h.call(30000, "bash", { command: "make" }).block, true);
});

test("a compaction restarts the grace and the blocked count", () => {
  const h = harness();
  for (let i = 0; i < 16; i += 1) h.call(260000, "bash", { command: "make" });
  h.handlers.session_compact({ reason: "overflow" });
  for (let i = 0; i < 8; i += 1) assert.equal(h.call(30000, "bash", { command: "make" }), undefined);
  assert.equal(h.call(30000, "bash", { command: "make" }).terminate, false);
});

test("a window no larger than the reserve yields at half of it, not at once", () => {
  const h = harness({ window: 32000 });
  assert.equal(h.call(15999, "bash", { command: "make" }), undefined);
  assert.match(h.result(16000), /forced yield/);
});

test("a result without a content list is left alone", () => {
  const h = harness();
  h.state.tokens = 30000;
  const ctx = { getContextUsage: () => ({ tokens: 30000, contextWindow: 328000 }) };
  assert.equal(h.handlers.tool_result({ toolName: "x" }, ctx), undefined);
});

test("the priming brief is recognised through a symlinked runs directory", () => {
  const dir = mkdtempSync(join(tmpdir(), "pi-ctx-"));
  try {
    mkdirSync(join(dir, "real"));
    symlinkSync(join(dir, "real"), join(dir, "link"));
    const handlers = {};
    createContextSignals({ on: (name, handler) => { handlers[name] = handler; } },
      { policy: shippedPolicy(), run: "demo", prime: join(dir, "link", "demo.prime.md") });
    const ctx = { cwd: dir, getContextUsage: () => ({ tokens: 260000, contextWindow: 328000 }) };
    const call = (path) => handlers.tool_call({ toolName: "write", input: { path } }, ctx);
    for (let i = 0; i < 8; i += 1) call("x");
    assert.equal(call("real/demo.prime.md"), undefined);
    assert.equal(call("real/other.md").block, true);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("an unknown size gives no note and structured content is kept", () => {
  const h = harness();
  assert.equal(h.result(null), null);
  h.state.tokens = 30000;
  const patch = h.handlers.tool_result({ content: [], structuredContent: { a: 1 } }, { getContextUsage: () => ({ tokens: 30000, contextWindow: 328000 }) });
  assert.deepEqual(patch.structuredContent, { a: 1 });
});

test("environment thresholds override the policy file", () => {
  const h = harness({ env: { E021_SOFT: "30000", E021_HARD: "60000" } });
  assert.match(h.result(30000), /soft threshold of 30k/);
  assert.match(h.result(60000), /forced yield/);
});

test("a broken policy is refused", () => {
  const dir = mkdtempSync(join(tmpdir(), "pi-ctx-"));
  try {
    const good = shippedPolicy();
    const refuse = (policy, pattern) => {
      const path = join(dir, "p.json");
      writeFileSync(path, JSON.stringify(policy));
      assert.throws(() => loadPolicy(path, {}), pattern);
    };
    refuse({ ...good, hard_tokens: "250000" }, /hard_tokens/);
    refuse({ ...good, step_tokens: 0 }, /step_tokens/);
    refuse({ ...good, soft_tokens: 0, hard_tokens: 0 }, /hard_tokens must be positive/);
    refuse({ ...good, texts: { ...good.texts, blocked_repeat: "stop" } }, /blocked_repeat must start with/);
    refuse({ ...good, soft_tokens: 300000 }, /soft_tokens/);
    refuse({ ...good, soft_tokens: 0 }, /soft_tokens must be positive/);
    refuse({ ...good, texts: { ...good.texts, how: "{how}" } }, /texts\.how may not name/);
    refuse({ ...good, texts: { ...good.texts, soft: "" } }, /texts\.soft/);
    refuse({ ...good, texts: { ...good.texts, status: "{nope}" } }, /unknown field/);
    assert.throws(() => shippedPolicy({ E021_SOFT: "abc" }), /soft_tokens/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("the extension refuses to load without the wrapper's variables", () => {
  const saved = { run: process.env.PI_CTX_RUN, prime: process.env.PI_CTX_PRIME };
  delete process.env.PI_CTX_RUN;
  delete process.env.PI_CTX_PRIME;
  try {
    assert.throws(() => extension({ on: () => {} }), /PI_CTX_RUN and PI_CTX_PRIME/);
  } finally {
    if (saved.run !== undefined) process.env.PI_CTX_RUN = saved.run;
    if (saved.prime !== undefined) process.env.PI_CTX_PRIME = saved.prime;
  }
});
