// Replay parity of the REAL adapters against the shared context policy (Step 6 slice 4,
// review row 6): the Claude hook (`hooks/ctx-hooks.py`) and the Pi extensions
// (`pi-ctx-note-extension.js`, `pi-ctx-extension.js`) must reach the same decisions as the
// ONE evaluator (`context-policy.mjs`, mirror of agctl.controller.context_policy) on the
// same fill values: threshold boundaries, grace exhaustion, reset, smaller/unknown windows,
// late/repeated events, own-subagent transcript selection, native-disabled compaction, an
// absent fill that must not invent advice, and wording shared with agctl.controller.orientation.
import { strict as assert } from "node:assert";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import extensionNote from "../pi-ctx-note-extension.js";
import { createContextSignals, loadPolicy } from "../pi-ctx-extension.js";
// A mutation seam (MUTATION_RUNNER): the real module unless a staged mutant names itself.
const { PolicyEngine, canonicalFromClaudeHook, canonicalFromPiExtension, growthNote, legacyPolicy, spawnedAdvice, WEIGH, FORWARD_HANDOFF_PATH } =
	await import(process.env.CONTEXT_POLICY_MODULE ? new URL(`file://${process.env.CONTEXT_POLICY_MODULE}`).href : "../context-policy.mjs");

const HERE = dirname(new URL(import.meta.url).pathname);
const CONTROLLER_DIR = join(HERE, "..");
const HOOK = join(CONTROLLER_DIR, "hooks", "ctx-hooks.py");
const REPO = join(HERE, "..", "..", "..");

// Python probe: load the REAL hook module by path and call its policy helpers.
const PY_HOOK = `
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("ctx_hooks_probe", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
req = json.loads(sys.argv[2])
out = {}
if "decisions" in req:
    out["decisions"] = [m.controller_policy_decision(fill, tuple(req["limits"])) for fill in req["decisions"]]
if "transcript" in req:
    out["transcript"] = m.transcript_of(req["transcript"])
out["weigh"] = m.WEIGH
sys.stdout.write(json.dumps(out))
`;

function pythonHook(request) {
	const done = spawnSync("python3", ["-I", "-c", PY_HOOK, HOOK, JSON.stringify(request)], {
		encoding: "utf8",
		timeout: 60_000,
		cwd: HERE,
	});
	assert.equal(done.status, 0, done.stderr);
	return JSON.parse(done.stdout);
}

// The same fill sequence through the Node mirror (controller ladder via pi-extension shape).
function mirrorDecisions(fills, limits) {
	const policy = {
		policy: "legacy",
		schema_version: 1,
		controller: {
			inform_tokens: limits[0],
			urge_tokens: limits[1],
			force_tokens: limits[2],
			force_grace_calls: limits[3],
			agent_soft_tokens: limits[0],
		},
		source: {},
	};
	const engine = new PolicyEngine({ policy: { ...legacyPolicy(), controller: { ...policy.controller } } });
	return fills.map((fill, seq) =>
		engine.decision("pi-extension", { sessionId: "s", seq, type: "request_usage", tokens: fill, ladder: "controller" }),
	);
}

// 1. The hook's engine decision and the mirror agree at every threshold boundary and grace.
{
	const limits = [200000, 250000, 300000, 15];
	const fills = [0, 199999, 200000, 249999, 250000, 299999, 300000, 300001];
	const hook = pythonHook({ decisions: fills, limits });
	const mirror = mirrorDecisions(fills, limits);
	hook.decisions.forEach((decision, i) => {
		assert.equal(decision.urgency, mirror[i].urgency, `urgency at ${fills[i]}`);
		assert.equal(decision.action, mirror[i].action, `action at ${fills[i]}`);
		assert.equal(decision.source.policy, "legacy");
	});
}

// 1b. The mirror's controller grace band: 15 calls pass, the 16th is denied, a handover call
// costs no grace, and a compaction resets the band (the same ladder the hook keeps on disk).
{
	const limits = [200000, 250000, 300000, 15];
	const engine = new PolicyEngine({ policy: { ...legacyPolicy(), controller: { ...legacyPolicy().controller, ...{ inform_tokens: limits[0], urge_tokens: limits[1], force_tokens: limits[2], force_grace_calls: limits[3] } } } });
	const step = (seq, kind, values = {}) => engine.decision("pi-extension", { sessionId: "g", seq, type: kind, tokens: 300000, ladder: "controller", ...values });
	step(0, "startup", { role: "controller", model: "m" });
	for (let i = 1; i <= 15; i += 1) assert.equal(step(i, "tool_call").action, "allow", `grace call ${i}`);
	assert.equal(step(16, "tool_call").action, "deny", "the 16th call past the force line is denied");
	assert.equal(step(17, "tool_call", { yield_call: undefined, handover: true }).action, "allow", "a handover call is allowed and not counted");
	assert.equal(step(18, "compaction").urgency, "reset");
	assert.equal(step(19, "tool_call").action, "allow", "the band resets after a compaction");
}

// 2. The REAL Pi note extension matches the mirror at every boundary, and never invents a note.
{
	const saved = { ...process.env };
	const handlers = {};
	extensionNote({ on: (name, cb) => { handlers[name] = cb; } });
	const at = (tokens) => {
		const patch = handlers.tool_result(
			{ content: [{ type: "text", text: "x" }] },
			{ getContextUsage: () => ({ tokens, contextWindow: 400000 }) },
		);
		return patch ? patch.content[patch.content.length - 1].text : null;
	};
	const policy = JSON.parse(spawnSync("python3", ["-I", "-c", `
import json, sys; sys.path.insert(0, sys.argv[1])
from agctl import controller_config as cc
s = cc.snapshot(env={}, warn=lambda m: None)
print(json.dumps(cc.json_projection(s)["fields"]["context.controller.force_tokens"]["value"]))
`, join(REPO, "agctl", "src")], { encoding: "utf8" }).stdout);
	const mirror = mirrorDecisions([199999, 200000, 250000, 300000], [200000, 250000, 300000, 15]);
	// First call speaks (index 1 cadence), each of these is a fresh crossing step.
	assert.doesNotMatch(at(199999), /advisory \(200k\)|urgent \(250k\)|FORCE at 300k/);
	assert.match(at(200000), /advisory \(200k\)/);
	assert.equal(mirror[1].urgency, "inform");
	assert.match(at(250000), /urgent \(250k\)/);
	assert.equal(mirror[2].urgency, "urge");
	const forceNote = at(300000);
	assert.match(forceNote, /FORCE at 300k/);
	assert.match(forceNote, /native auto-compaction is disabled/);
	assert.equal(mirror[3].urgency, "forced");
	assert.equal(policy, 300000);
	Object.assign(process.env, saved);
}

// 3. The REAL worker extension and the mirror worker ladder agree on the clamp and grace.
{
	const saved = { ...process.env };
	const handlers = {};
	const prime = join(tmpdir(), "unused-prime.md");
	const policy = loadPolicy(join(CONTROLLER_DIR, "context-policy.json"), {});
	createContextSignals({ on: (name, cb) => { handlers[name] = cb; } }, { policy, run: "r", prime });
	let tokens = 1000;
	const ctx = { cwd: "/w", getContextUsage: () => ({ tokens, contextWindow: 128000 }) };
	const call = (value, toolName = "bash", input = { command: "make" }) => {
		tokens = value;
		return handlers.tool_call({ toolName, input }, ctx);
	};
	// At a 128k window: hard = min(252000, max(128000-40000, 64000)) = 88000.
	assert.equal(call(87999), undefined);
	assert.equal(call(88000)?.block, undefined, "call 1 at hard sets the forced state and passes in the grace");
	for (let i = 0; i < 7; i += 1) assert.equal(call(88000), undefined, `grace call ${i + 2} passes`);
	const blocked = call(88000);
	assert.equal(blocked?.block, true, "after 8 grace calls the 9th call at hard is blocked");
	// Mirror worker ladder for the same window and sequence:
	const engine = new PolicyEngine({ policy: legacyPolicy() });
	const hard = engine.decision("pi-extension", { sessionId: "w", seq: 0, type: "request_usage", tokens: 1000, ladder: "worker", contextWindow: 128000 }).hard;
	assert.equal(hard, 88000);
	engine.decision("pi-extension", { sessionId: "w", seq: 1, type: "request_usage", tokens: 88000, ladder: "worker", contextWindow: 128000 });
	const actions = [];
	for (let i = 0; i < 9; i += 1) {
		actions.push(engine.decision("pi-extension", { sessionId: "w", seq: 2 + i, type: "tool_call", tokens: 88000, ladder: "worker", contextWindow: 128000 }).action);
	}
	assert.equal(actions[actions.length - 1], "block");
	assert.equal(actions.filter((a) => a === "allow").length, 8, "the mirror's grace is the same 8 calls");
	Object.assign(process.env, saved);
}

// 4. Unknown window: the worker extension keeps the configured hard limit; no invented clamp.
{
	const policy = loadPolicy(join(CONTROLLER_DIR, "context-policy.json"), {});
	const handlers = {};
	createContextSignals({ on: (name, cb) => { handlers[name] = cb; } }, { policy, run: "r", prime: "/tmp/p.md" });
	let tokens = 100000;
	const ctx = { cwd: "/w", getContextUsage: () => ({ tokens, contextWindow: undefined }) };
	const patch = handlers.tool_result({ content: [{ type: "text", text: "x" }] }, ctx);
	assert.match(patch.content[1].text, /100k of \?k used/);
	assert.equal(handlers.session_before_compact({ reason: "threshold" })?.cancel, undefined, "native threshold is not cancelled before the forced note");
	// late/repeated: the same usage twice at the same step does not repeat the status note
	assert.equal(handlers.tool_result({ content: [{ type: "text", text: "x" }] }, ctx), undefined);
	// the configured hard limit still applies when the window is unknown
	tokens = 252000;
	assert.match(handlers.tool_result({ content: [{ type: "text", text: "x" }] }, ctx).content[1].text, /252k of \?k used: forced yield/);
	assert.deepEqual(handlers.session_before_compact({ reason: "threshold" }), { cancel: true }, "native threshold is cancelled after the forced note");
}

// 5. Own-subagent transcript selection (the hook's transcript_of): a subagent reads its own file.
{
	const root = mkdtempSync(join(tmpdir(), "ctx-parity-"));
	try {
		const parent = join(root, "sess.jsonl");
		const own = join(root, "sess", "subagents", "agent-child1.jsonl");
		mkdirSync(dirname(own), { recursive: true });
		writeFileSync(parent, "\n");
		writeFileSync(own, "\n");
		const out = pythonHook({
			transcript: { session_id: "sess", transcript_path: parent, agent_id: "child1" },
		});
		assert.equal(out.transcript, own, "a subagent's own transcript, never its parent's");
		const top = pythonHook({ transcript: { session_id: "sess", transcript_path: parent } });
		assert.equal(top.transcript, parent);
	} finally {
		rmSync(root, { recursive: true, force: true });
	}
}

// 6. Orientation wording shared between ctx-hooks.py, the Node mirror and agctl.orientation.
{
	assert.equal(growthNote(150000, 112000, 20, 300000, "forced yield"),
		"[ctx 150k | +38k over 20 tool calls since the last marker (~1900 tokens/call) | ~78 calls to the 300k forced yield at this rate]");
	assert.equal(growthNote(150000, null, 20, 300000, "x"), "[ctx 150k]");
	assert.equal(spawnedAdvice(null, 200000).state, "unknown", "absent fill gives no invented advice");
	assert.equal(spawnedAdvice(199999, 200000).advice, null);
	const advised = spawnedAdvice(200000, 200000);
	assert.equal(advised.forced, false);
	assert.ok(advised.advice.includes(FORWARD_HANDOFF_PATH));
	const py = pythonHook({ weigh: true });
	assert.equal(py.weigh, WEIGH, "the hook's WEIGH sentence is the mirror's WEIGH");
	assert.equal(pythonHook({}).weigh, WEIGH);
}

// 7. Adapter normalisers produce one canonical body for the same observation.
{
	const claude = canonicalFromClaudeHook({ session_id: "s", seq: 0, kind: "request_usage", fill: 250000, ladder: "controller" });
	const pi = canonicalFromPiExtension({ sessionId: "s", seq: 0, type: "request_usage", tokens: 250000, ladder: "controller" });
	for (const key of ["schema", "session_id", "seq", "type", "tokens", "ladder"]) {
		assert.equal(claude[key], pi[key], key);
	}
	assert.equal(claude.origin, "claude-hook");
	assert.equal(pi.origin, "pi-extension");
}

console.log("PASS context-adapter-parity: hook/mirror boundaries, note boundary phrases, worker clamp+grace, unknown window, subagent transcript, shared wording, canonical normalisers");
