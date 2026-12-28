// Context signals for headless pi implementers (CTL-88).
//
// pi-impl.sh loads this next to the PID namespace extension. The agent learns
// its context size from notes appended to its own tool results, so it spends no
// tool call on it and no controller watches the session. At the hard limit (or
// after a compaction) only the calls needed to write the priming brief run.
//
// Thresholds and note texts live in the typed controller snapshot (wheel
// controller.defaults.toml < host controller.toml < caller env), read through the shared Node
// projection (`controller-config-projection.mjs`), never in a JSON literal beside this file.
// E021_SOFT and E021_HARD override the two thresholds. PI_CTX_RUN and PI_CTX_PRIME are set by
// the wrapper.
import { readFileSync, realpathSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { controllerConfigProjection, projectionFieldValue } from "./controller-config-projection.mjs";

const NUMBERS = ["soft_tokens", "hard_tokens", "step_tokens", "window_reserve_tokens", "hard_grace_calls", "hard_max_blocked"];
const TEXTS = ["status", "soft", "soft_repeat", "hard", "compacted", "blocked", "blocked_repeat", "how"];
// pi-impl.sh reads this prefix in the stream to classify a run the guard ended.
const BLOCKED_PREFIX = "[context] Blocked";
const FIELDS = ["used", "window", "soft", "hard", "left", "run", "prime", "how"];
const READ_ONLY_BASH = /^[ \t]*(?:git[ \t]+(?:status|log|diff|rev-parse)(?:[ \t][^\n\r;&|`$<>()]*)?|wc[ \t]+-c[ \t][^\n\r;&|`$<>()]*)[ \t]*$/;

// The worker policy object (the same JSON shape as the retired context-policy.json) built from
// the typed projection. Holds no defaults of its own: an absent or wrongly typed field refuses.
export function snapshotPolicy(projection = controllerConfigProjection()) {
  const { doc, origin } = projection;
  const policy = {};
  for (const key of NUMBERS) {
    const value = projectionFieldValue(doc, `context.worker.${key}`);
    if (!Number.isInteger(value) || value < 0) {
      throw new Error(`context policy: ${key} must be a non-negative integer (${origin})`);
    }
    policy[key] = value;
  }
  policy.texts = {};
  for (const key of TEXTS) {
    const text = projectionFieldValue(doc, `context.texts.${key}`);
    if (typeof text !== "string" || text === "") {
      throw new Error(`context policy: texts.${key} is missing (${origin})`);
    }
    policy.texts[key] = text;
  }
  return policy;
}

// Pure validation + env override of a policy object. `loadPolicy(path, env)` reads a JSON file
// (kept for fixtures/tests) and the extension default builds the object from the projection.
export function validatePolicy(policy, env) {
  for (const [key, name] of [["soft_tokens", "E021_SOFT"], ["hard_tokens", "E021_HARD"]]) {
    if (env[name] !== undefined && env[name] !== "") policy[key] = Number(env[name]);
  }
  for (const key of NUMBERS) {
    if (!Number.isInteger(policy[key]) || policy[key] < 0) throw new Error(`context policy: ${key} must be a non-negative integer`);
  }
  if (policy.step_tokens === 0) throw new Error("context policy: step_tokens must be positive");
  if (policy.hard_tokens === 0) throw new Error("context policy: hard_tokens must be positive");
  if (policy.soft_tokens === 0) throw new Error("context policy: soft_tokens must be positive");
  if (policy.soft_tokens > policy.hard_tokens) throw new Error("context policy: soft_tokens must not exceed hard_tokens");
  for (const key of TEXTS) {
    const text = policy.texts?.[key];
    if (typeof text !== "string" || text === "") throw new Error(`context policy: texts.${key} is missing`);
    for (const [, field] of text.matchAll(/\{([a-z]+)\}/g)) {
      if (!FIELDS.includes(field)) throw new Error(`context policy: texts.${key} names unknown field {${field}}`);
      // {how} is filled from texts.how, so that text cannot contain itself.
      if (key === "how" && field === "how") throw new Error("context policy: texts.how may not name {how}");
    }
  }
  for (const key of ["blocked", "blocked_repeat"]) {
    if (!policy.texts[key].startsWith(BLOCKED_PREFIX)) throw new Error(`context policy: texts.${key} must start with "${BLOCKED_PREFIX}"`);
  }
  return policy;
}

export function loadPolicy(path, env) {
  return validatePolicy(JSON.parse(readFileSync(path, "utf8")), env);
}

// The runs directory may be reached through a symlink: compare real paths. The
// file itself may not exist yet.
function canonical(path) {
  try {
    return realpathSync(path);
  } catch {
    try {
      return join(realpathSync(dirname(path)), basename(path));
    } catch {
      return path;
    }
  }
}

export function createContextSignals(pi, { policy, run, prime }) {
  let lastStep = -1;
  let softSaid = false;
  let forced = null; // "hard" | "compacted"
  let forcedSaid = false; // the instruction reached the agent in a tool result
  let callsSinceForced = 0;
  let blockedCalls = 0;

  // The limits move down for a model whose window ends before the configured
  // hard limit: the forced yield must come before the provider overflows. A
  // window no larger than the reserve yields at half of it, never at zero.
  function measure(ctx) {
    const usage = ctx?.getContextUsage?.();
    const window = usage?.contextWindow > 0 ? usage.contextWindow : null;
    const hard = window === null ? policy.hard_tokens : Math.min(policy.hard_tokens, Math.max(window - policy.window_reserve_tokens, Math.floor(window / 2)));
    const soft = Math.min(policy.soft_tokens, hard);
    const tokens = Number.isFinite(usage?.tokens) ? usage.tokens : null;
    if (forced === null && tokens !== null && tokens >= hard) forced = "hard";
    return { tokens, window, soft, hard };
  }

  function render(key, m) {
    const k = (n) => (n === null ? "?" : String(Math.round(n / 1000)));
    const values = {
      used: k(m.tokens), window: k(m.window), soft: k(m.soft), hard: k(m.hard),
      left: String(Math.max(0, policy.hard_grace_calls - callsSinceForced)), run, prime,
    };
    const fill = (text) => text.replace(/\{([a-z]+)\}/g, (_, field) => values[field]);
    values.how = fill(policy.texts.how);
    return fill(policy.texts[key]);
  }

  // At most one note per tool result: on the first result, on each new step of
  // growth and on crossing the soft threshold. In a forced yield every result of
  // the grace repeats the instruction with the calls left; after the grace it is
  // given only if it has not been given yet.
  function note(m) {
    if (forced !== null) {
      if (forcedSaid && callsSinceForced > policy.hard_grace_calls) return null;
      forcedSaid = true;
      return render(forced, m);
    }
    if (m.tokens === null) return null;
    const step = Math.floor(m.tokens / policy.step_tokens);
    const grew = step > lastStep;
    if (grew) lastStep = step;
    if (m.tokens >= m.soft) {
      if (!softSaid) {
        softSaid = true;
        return render("soft", m);
      }
      return grew ? render("soft_repeat", m) : null;
    }
    return grew ? render("status", m) : null;
  }

  function isYieldCall(event, ctx) {
    const input = event.input ?? {};
    if (["write", "edit", "read"].includes(event.toolName)) {
      return typeof input.path === "string" && canonical(resolve(ctx?.cwd ?? process.cwd(), input.path)) === canonical(prime);
    }
    if (event.toolName === "bash") {
      return typeof input.command === "string" && READ_ONLY_BASH.test(input.command) && !input.command.includes("--output");
    }
    return false;
  }

  pi.on("tool_call", (event, ctx) => {
    const m = measure(ctx);
    if (forced === null) return undefined;
    callsSinceForced += 1;
    if (callsSinceForced <= policy.hard_grace_calls || isYieldCall(event, ctx)) return undefined;
    blockedCalls += 1;
    // A run that keeps calling blocked tools is stalled: let the batch end it.
    // The long reason once; later ones stay short, near the end of the window.
    const reason = render(blockedCalls === 1 ? "blocked" : "blocked_repeat", m);
    return { block: true, reason, terminate: blockedCalls > policy.hard_max_blocked };
  });

  pi.on("tool_result", (event, ctx) => {
    // Without a content list the patch would replace the tool's output.
    if (!Array.isArray(event.content)) return undefined;
    const text = note(measure(ctx));
    if (text === null) return undefined;
    const patch = { content: [...event.content, { type: "text", text }] };
    if (event.structuredContent !== undefined) patch.structuredContent = event.structuredContent;
    return patch;
  });

  // Once the agent was told to yield, a threshold compaction would replace the
  // context the priming brief is written from. Before that pi keeps its normal
  // compaction. Overflow recovery always stays: without it the run just dies.
  pi.on("session_before_compact", (event) => (event.reason === "threshold" && forcedSaid ? { cancel: true } : undefined));

  pi.on("session_compact", () => {
    forced = "compacted";
    forcedSaid = false;
    callsSinceForced = 0;
    blockedCalls = 0;
  });
}

export default function (pi) {
  const run = process.env.PI_CTX_RUN;
  const prime = process.env.PI_CTX_PRIME;
  if (!run || !prime) throw new Error("pi context extension: PI_CTX_RUN and PI_CTX_PRIME must be set");
  const policy = validatePolicy(snapshotPolicy(), process.env);
  createContextSignals(pi, { policy, run, prime: resolve(prime) });
}
