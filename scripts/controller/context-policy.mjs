// Node mirror of `agctl.controller.context_policy` (the ONE evaluator both harness adapters
// feed; DESIGN §11/§12, review row 6). Kept byte-faithful to the Python module:
//
//   * canonical event schema `agctl-context-event/1` (startup, request_usage, tool_call,
//     ready, boundary, compaction) with a measured `origin`, normalised from the Claude hook
//     observation shape (`claude-hook`) and the Pi extension observation shape
//     (`pi-extension`);
//   * the declared legacy ladder named `legacy`, with each threshold's source, read from the
//     typed controller snapshot through the shared Node projection
//     (`controller-config-projection.mjs`) — no threshold literal lives here;
//   * ONE evaluator (`PolicyEngine`): controller pressure ladder and grace band (force note
//     left, handover calls never counted, below-force reset, startup/compaction reset), the
//     marker-only `agent` ladder, and the E-021 `worker` ladder with its window clamp;
//   * the wording helpers `growthNote`, `spawnedAdvice`, `WEIGH`, `FORWARD_HANDOFF_PATH`
//     identical to `agctl.controller.orientation`.
//
// A differential test (`agctl/tests/test_controller_policy_differential.py`) holds every
// decision identical to the Python engine for the same canonical event sequences.
import { controllerConfigProjection } from "./controller-config-projection.mjs";

export const EVENT_SCHEMA = "agctl-context-event/1";
export const DECISION_SCHEMA = "agctl-context-decision/1";
export const LEGACY_POLICY = "legacy";
export const ADAPTERS = ["claude-hook", "pi-extension"];
export const CANONICAL_TYPES = ["startup", "request_usage", "tool_call", "ready", "boundary", "compaction"];
export const LADDERS = ["controller", "worker", "agent"];
export const WORKER_NUMBERS = [
	"soft_tokens",
	"hard_tokens",
	"step_tokens",
	"window_reserve_tokens",
	"hard_grace_calls",
	"hard_max_blocked",
];
export const WORKER_TEXTS = ["status", "soft", "soft_repeat", "hard", "compacted", "blocked", "blocked_repeat", "how"];
export const TEXT_FIELDS = ["used", "window", "soft", "hard", "left", "run", "prime", "how"];
export const BLOCKED_PREFIX = "[context] Blocked";
const CONTROLLER_KEYS = ["inform_tokens", "urge_tokens", "force_tokens", "force_grace_calls", "agent_soft_tokens"];

// Same sentences as `agctl.controller.orientation` (a differential test holds them equal).
export const FORWARD_HANDOFF_PATH =
	"The forward-oriented report carries only what a successor would NOT otherwise have: " +
	"exact next actions, traps already hit, open files and worktrees, test commands, " +
	"in-flight identifiers, and the operator turns received.";
export const WEIGH =
	"Weigh the REMAINING EFFORT (how many units are left, and whether they fit), what already lives in tools and files " +
	"(commits, state files, logs, gate output) versus only in this conversation's prose, and how well the work would " +
	"resume from a prose readback alone.";

function isInt(value) {
	return typeof value === "number" && Number.isInteger(value);
}

function typedField(doc, dotted, minimum = 0) {
	const item = doc?.fields?.[dotted];
	if (item === undefined || item === null || typeof item !== "object" || item.present === false) {
		throw new Error(`${dotted} must be an integer >= ${minimum} (got null)`);
	}
	const value = item.value;
	if (typeof value === "boolean" || !isInt(value) || value < minimum) {
		throw new Error(`${dotted} must be an integer >= ${minimum} (got ${JSON.stringify(value)})`);
	}
	return { value, source: typeof item.source === "string" ? item.source : "" };
}

function textField(doc, dotted) {
	const item = doc?.fields?.[dotted];
	if (item === undefined || item === null || typeof item !== "object" || item.present === false) return undefined;
	return item.value;
}

function workerPolicy(doc, env) {
	const environment = env ?? {};
	const numbers = {};
	const source = {};
	for (const key of WORKER_NUMBERS) {
		const got = typedField(doc, `context.worker.${key}`, 0);
		numbers[key] = got.value;
		source[`context.worker.${key}`] = got.source;
	}
	for (const [key, name] of [
		["soft_tokens", "E021_SOFT"],
		["hard_tokens", "E021_HARD"],
	]) {
		const raw = environment[name];
		if (raw !== undefined && raw !== "") {
			if (!/^-?[0-9]+$/.test(String(raw))) {
				throw new Error(`${name} must be an integer (got ${JSON.stringify(raw)})`);
			}
			numbers[key] = Number(raw);
			source[`context.worker.${key}`] = `env:${name}`;
		}
	}
	for (const key of WORKER_NUMBERS) {
		const value = numbers[key];
		if (typeof value === "boolean" || !isInt(value) || value < 0) {
			throw new Error(`context policy: ${key} must be a non-negative integer`);
		}
	}
	for (const key of ["step_tokens", "hard_tokens", "soft_tokens"]) {
		if (numbers[key] === 0) throw new Error(`context policy: ${key} must be positive`);
	}
	if (numbers.soft_tokens > numbers.hard_tokens) {
		throw new Error("context policy: soft_tokens must not exceed hard_tokens");
	}
	const texts = {};
	for (const name of WORKER_TEXTS) {
		const text = textField(doc, `context.texts.${name}`);
		if (typeof text !== "string" || text === "") throw new Error(`context policy: texts.${name} is missing`);
		texts[name] = text;
	}
	for (const [name, text] of Object.entries(texts)) {
		for (const match of text.matchAll(/\{([a-z]+)\}/g)) {
			const field = match[1];
			if (!TEXT_FIELDS.includes(field)) throw new Error(`context policy: texts.${name} names unknown field {${field}}`);
		}
		if (name === "how" && text.includes("{how}")) throw new Error("context policy: texts.how may not name {how}");
	}
	for (const name of ["blocked", "blocked_repeat"]) {
		if (!texts[name].startsWith(BLOCKED_PREFIX)) {
			throw new Error(`context policy: texts.${name} must start with "${BLOCKED_PREFIX}"`);
		}
	}
	return { ...numbers, texts, source };
}

// The declared legacy ladder, named `legacy`, with each threshold's source. Reads the typed
// projection document (`controller-config-projection.mjs`); never a literal threshold.
export function legacyPolicy(options = {}) {
	const doc = options.doc ?? controllerConfigProjection().doc;
	const env = options.env ?? process.env;
	const values = {};
	const source = {};
	for (const key of CONTROLLER_KEYS) {
		const minimum = key === "force_grace_calls" ? 0 : 1;
		const got = typedField(doc, `context.controller.${key}`, minimum);
		values[key] = got.value;
		source[`context.controller.${key}`] = got.source;
	}
	const inform = values.inform_tokens;
	const urge = Math.max(inform, values.urge_tokens);
	const force = Math.max(urge, values.force_tokens);
	const worker = workerPolicy(doc, env);
	Object.assign(source, worker.source);
	return {
		policy: LEGACY_POLICY,
		schema_version: doc.schema_version,
		controller: {
			inform_tokens: inform,
			urge_tokens: urge,
			force_tokens: force,
			force_grace_calls: values.force_grace_calls,
			agent_soft_tokens: values.agent_soft_tokens,
		},
		worker,
		source,
	};
}

function validateCanonical(event) {
	if (event === null || typeof event !== "object" || Array.isArray(event)) {
		throw new Error("canonical event must be an object");
	}
	if (event.schema !== EVENT_SCHEMA) throw new Error(`canonical event schema must be ${EVENT_SCHEMA}`);
	if (typeof event.session_id !== "string" || !event.session_id) {
		throw new Error("canonical event requires a non-empty session_id");
	}
	if (!isInt(event.seq) || event.seq < 0) throw new Error("canonical event seq must be a non-negative integer");
	if (!CANONICAL_TYPES.includes(event.type)) throw new Error(`unknown canonical event type ${JSON.stringify(event.type)}`);
	if (typeof event.origin !== "string" || !event.origin) throw new Error("canonical event requires a measured origin");
	if (![null, undefined, ...LADDERS].includes(event.ladder)) {
		throw new Error("canonical event has an unknown ladder");
	}
	if (event.type === "startup") {
		for (const key of ["role", "model"]) {
			if (typeof event[key] !== "string" || !event[key]) throw new Error("startup event requires role and model");
		}
	}
}

function canonical(origin, sid, seq, type, values) {
	const event = { schema: EVENT_SCHEMA, origin, session_id: sid, seq, type };
	for (const [key, value] of Object.entries(values)) {
		if (value !== undefined && value !== null) event[key] = value;
	}
	validateCanonical(event);
	return event;
}

export function canonicalFromClaudeHook(observation) {
	if (observation === null || typeof observation !== "object" || Array.isArray(observation)) {
		throw new Error("observation must be an object");
	}
	return canonical("claude-hook", observation.session_id, observation.seq, observation.kind, {
		tokens: observation.fill,
		tool: observation.tool_name,
		text: observation.text,
		tag: observation.tag,
		role: observation.role,
		model: observation.model,
		ladder: observation.ladder,
		window: observation.window,
		handover: observation.handover,
		yield_call: observation.yield_call,
	});
}

export function canonicalFromPiExtension(observation) {
	if (observation === null || typeof observation !== "object" || Array.isArray(observation)) {
		throw new Error("observation must be an object");
	}
	return canonical("pi-extension", observation.sessionId, observation.seq, observation.type, {
		tokens: observation.tokens,
		tool: observation.toolName,
		text: observation.text,
		tag: observation.tag,
		role: observation.role,
		model: observation.model,
		ladder: observation.ladder,
		window: observation.contextWindow,
		handover: observation.handover,
		yield_call: observation.yield_call,
	});
}

function clampHard(policy, window) {
	const worker = policy.worker;
	if (isInt(window) && window > 0) {
		return Math.min(worker.hard_tokens, Math.max(window - worker.window_reserve_tokens, Math.floor(window / 2)));
	}
	return worker.hard_tokens;
}

export function controllerUrgency(tokens, controller) {
	if (tokens >= controller.force_tokens) return "forced";
	if (tokens >= controller.urge_tokens) return "urge";
	if (tokens >= controller.inform_tokens) return "inform";
	return "below_inform";
}

function blankState() {
	return { grace_used: 0, worker_forced: null, worker_calls: 0, blocked: 0, ladder: "controller" };
}

const SOURCE_KEY = {
	controller: "context.controller.force_tokens",
	worker: "context.worker.hard_tokens",
	agent: "context.controller.agent_soft_tokens",
};

// One evaluator for both adapter shapes. `legacy` is the only active policy.
export class PolicyEngine {
	constructor(options = {}) {
		this.policy = options.policy === undefined || options.policy === null ? legacyPolicy(options) : options.policy;
		this._states = new Map();
	}

	_source(ladder) {
		const key = SOURCE_KEY[ladder];
		return { policy: LEGACY_POLICY, key, origin: this.policy.source[key] ?? "supplied-policy" };
	}

	decision(adapter, observation) {
		if (adapter === "claude-hook") return this.apply(canonicalFromClaudeHook(observation));
		if (adapter === "pi-extension") return this.apply(canonicalFromPiExtension(observation));
		throw new Error(`unknown adapter ${JSON.stringify(adapter)}`);
	}

	apply(event) {
		validateCanonical(event);
		const sid = event.session_id;
		if (!this._states.has(sid)) this._states.set(sid, blankState());
		const state = this._states.get(sid);
		const ladder = event.ladder ?? state.ladder;
		const base = {
			schema: DECISION_SCHEMA,
			policy: LEGACY_POLICY,
			origin: event.origin,
			session_id: sid,
			seq: event.seq,
			ladder,
			source: this._source(ladder),
		};
		const kind = event.type;
		if (kind === "startup" || kind === "compaction") {
			this._states.set(sid, { ...blankState(), ladder });
			return { ...base, action: "allow", urgency: "reset", reason: `${kind} resets the grace band` };
		}
		if (kind === "ready" || kind === "boundary") {
			return { ...base, action: "allow", urgency: "marker", reason: `${kind} marker observed` };
		}
		const tokens = event.tokens ?? null;
		const measure = kind === "request_usage";
		if (ladder === "agent") {
			const soft = this.policy.controller.agent_soft_tokens;
			const urgency = tokens === null ? "unknown" : tokens >= soft ? "agent_soft" : "below_soft";
			return {
				...base,
				action: measure ? "note" : "allow",
				urgency,
				soft,
				reason: "spawned sessions get marker-only advice; no forced yield",
			};
		}
		if (ladder === "worker") {
			const worker = this.policy.worker;
			const hard = clampHard(this.policy, event.window);
			const soft = Math.min(worker.soft_tokens, hard);
			if (state.worker_forced === null && tokens !== null && tokens >= hard) state.worker_forced = "hard";
			if (state.worker_forced === null) {
				const urgency = tokens !== null && tokens >= soft ? "soft" : "below_soft";
				return { ...base, action: measure ? "note" : "allow", urgency, soft, hard };
			}
			let left = Math.max(0, worker.hard_grace_calls - state.worker_calls);
			if (measure) return { ...base, action: "note", urgency: "forced", left, soft, hard };
			if (event.yield_call) {
				return { ...base, action: "allow", urgency: "yield", grace_used: state.worker_calls, left, soft, hard };
			}
			state.worker_calls += 1;
			const used = state.worker_calls;
			left = Math.max(0, worker.hard_grace_calls - used);
			if (used <= worker.hard_grace_calls) {
				return { ...base, action: "allow", urgency: "forced", grace_used: used, left, soft, hard };
			}
			state.blocked += 1;
			return {
				...base,
				action: "block",
				urgency: "blocked",
				grace_used: used,
				left,
				terminate: state.blocked > worker.hard_max_blocked,
				soft,
				hard,
			};
		}
		const controller = this.policy.controller;
		if (tokens === null) {
			return { ...base, action: "allow", urgency: "unknown", reason: "context fill was not observed" };
		}
		const force = controller.force_tokens;
		const grace = controller.force_grace_calls;
		const urgency = controllerUrgency(tokens, controller);
		if (tokens < force) {
			state.grace_used = 0;
			return { ...base, action: measure ? "note" : "allow", urgency, left: grace };
		}
		if (measure) {
			return { ...base, action: "note", urgency: "forced", left: Math.max(0, grace - state.grace_used) };
		}
		if (event.handover) {
			return {
				...base,
				action: "allow",
				urgency: "forced",
				handover: true,
				left: Math.max(0, grace - state.grace_used),
			};
		}
		state.grace_used += 1;
		const used = state.grace_used;
		const allowed = used <= grace;
		return {
			...base,
			action: allowed ? "allow" : "deny",
			urgency: "forced",
			grace_used: used,
			grace,
			left: Math.max(0, grace - used),
		};
	}
}

export function createPolicyEngine(options = {}) {
	return new PolicyEngine(options);
}

// The free context marker, worded exactly as ctx-hooks.py's legacy `growth_marker`
// (orientation.growth_note).
export function growthNote(fill, previous, calls, target, label) {
	if (!isInt(fill) || fill < 0) throw new Error("fill must be a non-negative integer");
	if (previous !== null && previous !== undefined && (!isInt(previous) || previous < 0)) {
		throw new Error("previous must be a non-negative integer or None");
	}
	if (!isInt(calls) || calls < 0) throw new Error("calls must be a non-negative integer");
	if (!isInt(target) || target <= 0) throw new Error("target must be a positive integer");
	if (typeof label !== "string" || !label) throw new Error("label must be a non-empty string");
	const k = Math.floor(fill / 1000);
	if (!previous) return `[ctx ${k}k]`;
	const perCall = calls ? (fill - previous) / calls : 0;
	let text = `[ctx ${k}k | +${Math.floor((fill - previous) / 1000)}k over ${calls} tool calls since the last marker`;
	if (perCall > 0 && fill < target) {
		text +=
			` (~${Math.trunc(perCall)} tokens/call) | ~${Math.trunc((target - fill) / perCall)} ` +
			`calls to the ${Math.floor(target / 1000)}k ${label} at this rate`;
	}
	return `${text}]`;
}

// Marker-only lifecycle advice for a spawned session: no forced yield, ever.
export function spawnedAdvice(fill, softTokens) {
	if (!isInt(softTokens) || softTokens <= 0) throw new Error("soft_tokens must be a positive integer");
	if (fill !== null && fill !== undefined && (!isInt(fill) || fill < 0)) {
		throw new Error("fill must be a non-negative integer or None");
	}
	const base = { ladder: "agent", soft_tokens: softTokens, forced: false, action: "allow" };
	if (fill === null || fill === undefined) return { ...base, state: "unknown", advice: null };
	if (fill < softTokens) return { ...base, state: "below_soft", advice: null };
	const advice =
		`[agent] Past ${Math.floor(softTokens / 1000)}k: at the next semantic boundary (a unit of work ` +
		"is finished, its outcome is durably recorded, nothing half-edited) finish or return " +
		"PARTIAL with a forward-oriented handoff report. " +
		`${FORWARD_HANDOFF_PATH} ${WEIGH} The controller decides who continues.`;
	return { ...base, state: "agent_soft", action: "note", advice };
}
