// Test for pi-ctx-note-extension.js (F6): the note must work in BOTH modes, honour the
// precedence PI_CTX_COMPACT_HINT > AGCTL_CTX_COMPACT_HINT > 60, and never touch tool results
// that have no content list. A fake `pi` captures the handlers; no harness is started.
import { strict as assert } from "node:assert";
import extension from "../pi-ctx-note-extension.js";
import { controllerConfigProjection, projectionFieldValue } from "../controller-config-projection.mjs";

function harness(env) {
	for (const [key, value] of Object.entries(env)) {
		if (value === undefined) delete process.env[key];
		else process.env[key] = value;
	}
	const handlers = {};
	const pi = { on: (name, cb) => { handlers[name] = cb; } };
	extension(pi);
	return {
		run(content = [{ type: "text", text: "tool output" }], tokens = 77000, window = 328000) {
			const ctx = { getContextUsage: () => ({ tokens, contextWindow: window }) };
			const patch = handlers.tool_result({ content }, ctx);
			if (!patch) return null;
			return patch.content[patch.content.length - 1].text;
		},
	};
}

// Non-interactive: no pane, every call (PI_CTX_EVERY_CALLS=1), no run name.
{
	const fake = harness({ TMUX_PANE: undefined, PI_CTX_EVERY_CALLS: "1", PI_CTX_STEP_TOKENS: "1000", PI_CTX_COMPACT_HINT: undefined, AGCTL_CTX_COMPACT_HINT: undefined, PI_CTX_RUN: undefined });
	const note = fake.run();
	assert.match(note, /^\[ctx\] /);
	assert.match(note, /pane n\/a/, "a headless session must say pane n/a, not a fake pane");
	assert.match(note, /77k\/328k \(23.5%\)/);
	assert.doesNotMatch(note, /consider \/compact/, "23.5% is below the default 60% hint");
}

// Interactive: pane shown, run name shown when PI_CTX_RUN is set, and the hint comes from
// PI_CTX_COMPACT_HINT when set, else from AGCTL_CTX_COMPACT_HINT.
{
	const fake = harness({ TMUX_PANE: "%87", PI_CTX_EVERY_CALLS: "1", PI_CTX_STEP_TOKENS: "1000", PI_CTX_COMPACT_HINT: "20", PI_CTX_RUN: "review-x" });
	const note = fake.run();
	assert.match(note, /pane %87/);
	assert.match(note, /run review-x/);
	assert.match(note, /consider \/compact/, "the explicit 20% hint must fire at 23.5%");
}
{
	const fake = harness({ TMUX_PANE: "%88", PI_CTX_EVERY_CALLS: "1", PI_CTX_STEP_TOKENS: "1000", PI_CTX_COMPACT_HINT: undefined, AGCTL_CTX_COMPACT_HINT: "15" });
	assert.match(fake.run(), /consider \/compact/, "the agctl fallback hint must fire at 23.5%");
}

// A result without a content list is left ALONE: patching it would replace the tool's output.
{
	const fake = harness({ TMUX_PANE: "%87", PI_CTX_EVERY_CALLS: "1" });
	const handlers = {};
	// Rebuild to reach the raw handler (run() always supplies content).
	const pi = { on: (name, cb) => { handlers[name] = cb; } };
	extension(pi);
	const patch = handlers.tool_result({ content: undefined }, { getContextUsage: () => ({ tokens: 1000, contextWindow: 328000 }) });
	assert.equal(patch, undefined, "a content-less result must not be patched");
	assert.ok(fake);
}

// DEC-015 controller ladder: from the policy's inform/urge/force thresholds the note carries the
// ladder texts in the SAME [ctx] line; below inform it keeps the percent hint only. Values come
// from the typed controller snapshot through the shared Node projection (the ONE evaluator,
// agctl.controller_config), never a literal here.
{
	const { doc } = controllerConfigProjection();
	const policy = {
		inform_tokens: projectionFieldValue(doc, "context.controller.inform_tokens"),
		urge_tokens: projectionFieldValue(doc, "context.controller.urge_tokens"),
		force_tokens: projectionFieldValue(doc, "context.controller.force_tokens"),
		force_grace_calls: projectionFieldValue(doc, "context.controller.force_grace_calls"),
	};
	const saved = { ...process.env };
	for (const [key, value] of Object.entries({ PI_CTX_EVERY_CALLS: "1", PI_CTX_STEP_TOKENS: "1000", PI_CTX_COMPACT_HINT: undefined, AGCTL_CTX_COMPACT_HINT: undefined })) {
		if (value === undefined) delete process.env[key];
		else process.env[key] = value;
	}
	const make = () => {
		const handlers = {};
		extension({ on: (name, cb) => { handlers[name] = cb; } });
		return (tokens) => handlers.tool_result(
			{ content: [{ type: "text", text: "tool output" }] },
			{ getContextUsage: () => ({ tokens, contextWindow: policy.force_tokens + 28000 }) },
		)?.content?.[1]?.text;
	};
	const below = make();
	assert.doesNotMatch(below(policy.inform_tokens - 1), /advisory|urgent|FORCE at/, "below inform the ladder texts are absent");
	const informNote = make()(policy.inform_tokens);
	assert.match(informNote, new RegExp(`advisory \\(${policy.inform_tokens / 1000}k\\)`));
	assert.doesNotMatch(informNote, /consider \/compact/, "the ladder replaces the percent hint from inform on");
	assert.match(make()(policy.urge_tokens), new RegExp(`urgent \\(${policy.urge_tokens / 1000}k\\)`));
	const forceNote = make()(policy.force_tokens);
	assert.match(forceNote, new RegExp(`FORCE at ${policy.force_tokens / 1000}k`));
	assert.match(forceNote, /self-compact now: write the handover and end the turn; the compaction runs at agent_end/);
	assert.match(forceNote, /native auto-compaction is disabled/);
	assert.match(forceNote, new RegExp(`${policy.force_grace_calls} grace tool calls`));
	assert.match(forceNote, /^\[ctx\] /, "the ladder text lives in the same [ctx] note line");
	Object.assign(process.env, saved);
}

// Cadence: with the default 15 calls and a step far above the current size, only every 15th
// call speaks. (Fresh module instance so the counter starts at zero.)
{
	const saved = { ...process.env };
	delete process.env.PI_CTX_EVERY_CALLS;
	delete process.env.PI_CTX_STEP_TOKENS;
	delete process.env.TMUX_PANE;
	const handlers = {};
	extension({ on: (name, cb) => { handlers[name] = cb; } });
	const ctx = { getContextUsage: () => ({ tokens: 1000, contextWindow: 328000 }) };
	const spoken = [];
	for (let i = 1; i <= 30; i += 1) {
		const patch = handlers.tool_result({ content: [{ type: "text", text: "x" }] }, ctx);
		if (patch) spoken.push(i);
	}
	assert.deepEqual(spoken, [1, 15, 30], "the note speaks on the FIRST result, then on the 15th and 30th call");
	Object.assign(process.env, saved);
}

console.log("PASS pi-ctx-note: pane n/a headless, pane/run interactive, hint precedence, DEC-015 ladder, cadence, content-less passthrough");
