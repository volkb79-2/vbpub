const assert = require("node:assert/strict");
const { test } = require("node:test");
const { cleanArgs, gatherArgs, planDetachedRestore } = require("../out/sessionActions.js");

function session(id, { attached = false, cls = "IDLE" } = {}) {
  return {
    id,
    name: `session-${id}`,
    created: 0,
    path: "/workspace",
    windows: 1,
    attached,
    attached_ttys: attached ? ["/dev/pts/1"] : [],
    label: "",
    kind: "shell",
    panes: [{ pane_id: "%1", path: "/workspace", command: "zsh" }],
    cls,
    reason: "idle shell",
  };
}

test("restore plans include idle detached sessions and skip attached or already-opening sessions", () => {
  const sessions = [
    session("$1", { cls: "AGENT" }),
    session("$2", { cls: "IDLE" }),
    session("$3", { attached: true }),
    session("$4", { cls: "LIVE" }),
  ];

  const plan = planDetachedRestore(sessions, new Set(["$4"]));

  assert.deepEqual(plan.detached.map(({ id }) => id), ["$1", "$2"]);
  assert.equal(plan.attachedCount, 1);
  assert.equal(plan.alreadyOpeningCount, 1);
});

test("gather arguments preserve the chosen target as a single argument", () => {
  assert.deepEqual(gatherArgs("$29", false), ["gather", "$29"]);
  assert.deepEqual(gatherArgs("$29", true), ["gather", "$29", "--include-attached"]);
});

test("cleanup arguments distinguish normal suggestions from REVIEW candidates", () => {
  assert.deepEqual(cleanArgs(false), ["clean"]);
  assert.deepEqual(cleanArgs(true), ["clean", "--all"]);
});
