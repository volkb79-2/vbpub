// Interactive context/pane signal (companion to pi-ctx-extension.js, which is the HEADLESS
// implementer guard and BLOCKS calls near the hard limit -- never load that one in a controller
// session). This extension only APPENDS one note to a tool result, so a running session learns
// its tmux pane and its context size without spending a tool call:
//
//   [ctx] pane %87 · 77k/328k (23.6%) · every 15 calls / 10k step
//
// When it speaks: every PI_CTX_EVERY_CALLS tool calls (default 15), and whenever the session
// crosses a PI_CTX_STEP_TOKENS boundary (default 10000 tokens). From the policy's controller ladder
// the note carries the DEC-015 texts (inform_tokens advisory, urge_tokens urgent, force_tokens
// "self-compact now: write the handover and end the turn; the compaction runs at agent_end" --
// pi-ctl compacts at agent_end because native auto-compaction is disabled). Below inform_tokens the
// note keeps the percent hint to consider /compact. The decision stays advisory; the mechanical
// stop is pi-ctl's tool_call guard. The hint is
// PI_CTX_COMPACT_HINT, else AGCTL_CTX_COMPACT_HINT (agctl's context-economy value when it exports
// one), else the policy's compact_hint_percent. A value below the note's floor is
// REFUSED at load, never silently clamped. Non-interactive runs print `pane n/a` and, when PI_CTX_RUN is set, the run name:
// context must be knowable in EVERY mode, so this extension is safe to load headless too.
//
// Loaded from ~/.pi/agent/extensions/ (global, one level deep, discovered at session start).
// Install: ln -sf <repo>/scripts/controller/pi-ctx-note-extension.js ~/.pi/agent/extensions/
//
// The numbers come from the typed controller snapshot (the ONE owner), NOT from literals or text
// here: this file is reached through a SYMLINK, and the shared projection module resolves the
// checkout's agctl/src from its own REAL path (or the deployed bin/controller-config.json).
import { controllerConfigProjection, projectionFieldValue } from "./controller-config-projection.mjs";
import { PolicyEngine } from "./context-policy.mjs";

function controllerPolicy() {
  const { doc, origin } = controllerConfigProjection();
  const policy = {};
  for (const key of ["note_every_calls", "note_step_tokens", "compact_hint_percent",
    "inform_tokens", "urge_tokens", "force_tokens", "force_grace_calls"]) {
    const value = projectionFieldValue(doc, `context.controller.${key}`);
    if (!Number.isInteger(value) || value <= 0) {
      throw new Error(`context policy: controller.${key} must be a positive integer (${origin})`);
    }
    policy[key] = value;
  }
  return policy;
}

export default function (pi) {
  const policy = controllerPolicy();
  const atLeast = (name, raw, floor, fallback) => {
    const value = Number(raw ?? fallback);
    if (!Number.isFinite(value) || value < floor) {
      throw new Error(`${name} must be a number >= ${floor} (got ${raw ?? fallback})`);
    }
    return value;
  };
  const everyCalls = atLeast("PI_CTX_EVERY_CALLS", process.env.PI_CTX_EVERY_CALLS, 1, policy.note_every_calls);
  const stepTokens = atLeast("PI_CTX_STEP_TOKENS", process.env.PI_CTX_STEP_TOKENS, 1000, policy.note_step_tokens);
  const hintAt = atLeast(
    "compact hint percent",
    process.env.PI_CTX_COMPACT_HINT || process.env.AGCTL_CTX_COMPACT_HINT,
    10,
    policy.compact_hint_percent,
  );
  // ONE derivation of the force line with pi-ctl/core.mjs's guard and trigger (review finding 6):
  // PI_CTL_COMPACT_AT moves the note's FORCE threshold together with the guard and trigger, else
  // the typed controller configuration's context.controller.force_tokens. The same variable, same validation.
  const forceAt = process.env.PI_CTL_COMPACT_AT === undefined || process.env.PI_CTL_COMPACT_AT === ""
    ? policy.force_tokens
    : Number(process.env.PI_CTL_COMPACT_AT);
  if (!Number.isSafeInteger(forceAt) || forceAt <= 0 || forceAt > 2000000) {
    throw new Error(`PI_CTL_COMPACT_AT must be an integer from 1 to 2000000 (got ${process.env.PI_CTL_COMPACT_AT})`);
  }
  const pane = process.env.TMUX_PANE || null;
  const run = process.env.PI_CTX_RUN || null;
  let calls = 0;
  let lastStep = -1;
  // The shared evaluator (`context-policy.mjs`, mirror of agctl.controller.context_policy)
  // decides the controller ladder; this extension renders the DEC-015 texts from that decision.
  const ladder = new PolicyEngine({
    policy: {
      policy: "legacy",
      schema_version: 1,
      controller: {
        inform_tokens: policy.inform_tokens,
        urge_tokens: policy.urge_tokens,
        force_tokens: forceAt,
        force_grace_calls: policy.force_grace_calls,
        agent_soft_tokens: policy.inform_tokens,
      },
      source: {},
    },
  });
  const urgencyAt = (tokens) =>
    ladder.decision("claude-hook", {
      session_id: "pi-ctx-note",
      seq: calls,
      kind: "request_usage",
      fill: tokens,
      ladder: "controller",
    }).urgency;

  pi.on("tool_result", (event, ctx) => {
    // Without a content list the patch would REPLACE the tool's output instead of appending.
    if (!Array.isArray(event.content)) return undefined;
    calls += 1;
    const usage = (ctx && typeof ctx.getContextUsage === "function" && ctx.getContextUsage()) || {};
    const tokens = Number.isFinite(usage.tokens) ? usage.tokens : null;
    const window = Number.isFinite(usage.contextWindow) && usage.contextWindow > 0 ? usage.contextWindow : null;
    const step = tokens === null ? lastStep : Math.floor(tokens / stepTokens);
    const crossed = tokens !== null && step > lastStep;
    if (tokens !== null) lastStep = step;
    if (!crossed && calls % everyCalls !== 0) return undefined;

    const k = (n) => (n === null ? "?" : String(Math.round(n / 1000)));
    const pct = tokens !== null && window !== null ? ((tokens / window) * 100).toFixed(1) : "?";
    const hintSource = process.env.PI_CTX_COMPACT_HINT
      ? "env"
      : process.env.AGCTL_CTX_COMPACT_HINT
        ? "agctl"
        : "policy";
    const parts = [
      pane ? `pane ${pane}` : "pane n/a",
      `${k(tokens)}k/${k(window)}k (${pct}%)`,
      `every ${everyCalls} calls / ${stepTokens / 1000}k step (hint ${hintSource} ${hintAt}%)`,
    ];
    if (run) parts.push(`run ${run}`);
    // DEC-015 ("One policy: disable native, pi-ctl at force"): the controller pressure ladder is
    // advisory here (the mechanical stop is pi-ctl's tool_call guard and its agent_end compaction).
    // Below inform_tokens the note keeps its percent hint; from inform_tokens on it carries the
    // ladder text derived from the typed controller configuration's context.controller block.
    if (tokens !== null) {
      const urgency = urgencyAt(tokens);
      if (urgency === "forced") {
        parts.push(
          `FORCE at ${forceAt / 1000}k: self-compact now: write the handover and end the turn; ` +
          `the compaction runs at agent_end (native auto-compaction is disabled; ${policy.force_grace_calls} grace tool calls, then pi-ctl blocks every call except the handover and the ctl compact call)`,
        );
      } else if (urgency === "urge") {
        parts.push(
          `urgent (${policy.urge_tokens / 1000}k): at the next semantic boundary STOP voluntarily and compact: ` +
          `write the handover (controller-handover skill) and finish-up; force at ${forceAt / 1000}k`,
        );
      } else if (urgency === "inform") {
        parts.push(
          `advisory (${policy.inform_tokens / 1000}k): plan a voluntary stop for compaction at the next semantic boundary and ` +
          `write the handover (controller-handover skill); urge at ${policy.urge_tokens / 1000}k, force at ${forceAt / 1000}k`,
        );
      } else if (pct !== "?" && Number(pct) >= hintAt) {
        parts.push("consider /compact");
      }
    } else if (pct !== "?" && Number(pct) >= hintAt) {
      parts.push("consider /compact");
    }
    const text = `[ctx] ${parts.join(" · ")}`;
    const patch = { content: [...event.content, { type: "text", text }] };
    if (event.structuredContent !== undefined) patch.structuredContent = event.structuredContent;
    return patch;
  });
}
