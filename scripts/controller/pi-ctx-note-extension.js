// Interactive context/pane signal (companion to pi-ctx-extension.js, which is the HEADLESS
// implementer guard and BLOCKS calls near the hard limit -- never load that one in a controller
// session). This extension only APPENDS one note to a tool result, so a running session learns
// its tmux pane and its context size without spending a tool call:
//
//   [ctx] pane %87 · 77k/328k (23.6%) · every 15 calls / 10k step
//
// When it speaks: every PI_CTX_EVERY_CALLS tool calls (default 15), and whenever the session
// crosses a PI_CTX_STEP_TOKENS boundary (default 10000 tokens). Above the compaction hint the note
// says to consider /compact -- the decision stays with the session. The hint is
// PI_CTX_COMPACT_HINT, else AGCTL_CTX_COMPACT_HINT (agctl's context-economy value when it exports
// one), else 60. Non-interactive runs print `pane n/a` and, when PI_CTX_RUN is set, the run name:
// context must be knowable in EVERY mode, so this extension is safe to load headless too.
//
// Loaded from ~/.pi/agent/extensions/ (global, one level deep, discovered at session start).
// Install: ln -sf <repo>/scripts/controller/pi-ctx-note-extension.js ~/.pi/agent/extensions/
export default function (pi) {
  const everyCalls = Math.max(1, Number(process.env.PI_CTX_EVERY_CALLS || 15));
  const stepTokens = Math.max(1000, Number(process.env.PI_CTX_STEP_TOKENS || 10000));
  const hintAt = Math.max(10, Number(process.env.PI_CTX_COMPACT_HINT || process.env.AGCTL_CTX_COMPACT_HINT || 60));
  const pane = process.env.TMUX_PANE || null;
  const run = process.env.PI_CTX_RUN || null;
  let calls = 0;
  let lastStep = -1;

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
    const parts = [
      pane ? `pane ${pane}` : "pane n/a",
      `${k(tokens)}k/${k(window)}k (${pct}%)`,
      `every ${everyCalls} calls / ${stepTokens / 1000}k step`,
    ];
    if (run) parts.push(`run ${run}`);
    if (pct !== "?" && Number(pct) >= hintAt) parts.push("consider /compact");
    const text = `[ctx] ${parts.join(" · ")}`;
    const patch = { content: [...event.content, { type: "text", text }] };
    if (event.structuredContent !== undefined) patch.structuredContent = event.structuredContent;
    return patch;
  });
}
