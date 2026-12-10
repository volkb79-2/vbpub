const assert = require("node:assert/strict");
const { afterEach, test } = require("node:test");
const { chmodSync, mkdtempSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { listSessions, MdtTmuxError } = require("../out/mdtTmux.js");

const temporaryDirectories = [];

afterEach(() => {
  for (const directory of temporaryDirectories.splice(0)) {
    rmSync(directory, { recursive: true, force: true });
  }
});

function commandReturning(stdout, { stderr = "", exitCode = 0 } = {}) {
  const directory = mkdtempSync(join(tmpdir(), "mdt-tmux-extension-test-"));
  temporaryDirectories.push(directory);
  const executable = join(directory, "mdt-tmux");
  const script = [
    "#!/usr/bin/env node",
    'if (JSON.stringify(process.argv.slice(2)) !== \'["list","--json"]\') { process.stderr.write("unexpected arguments"); process.exit(71); }',
    `process.stdout.write(${JSON.stringify(stdout)});`,
    `process.stderr.write(${JSON.stringify(stderr)});`,
    `process.exit(${exitCode});`,
    "",
  ].join("\n");
  writeFileSync(executable, script, { mode: 0o700 });
  chmodSync(executable, 0o700);
  return executable;
}

function validSession() {
  return {
    id: "$29",
    name: "vbpub-hostobs",
    created: 123,
    path: "/workspaces/vbpub",
    windows: 1,
    attached: false,
    attached_ttys: [],
    label: "hostobs",
    kind: "agent",
    panes: [{ pane_id: "%30", path: "/workspaces/vbpub", command: "pi" }],
    cls: "AGENT",
    reason: "pi runs in pane %30",
  };
}

test("listSessions accepts the empty JSON session list", async () => {
  assert.deepEqual(await listSessions(commandReturning("[]")), []);
});

test("listSessions validates and preserves session and pane details", async () => {
  const [session] = await listSessions(commandReturning(JSON.stringify([validSession()])));

  assert.equal(session.id, "$29");
  assert.equal(session.cls, "AGENT");
  assert.equal(session.panes[0].pane_id, "%30");
});

test("listSessions reports invalid JSON as an actionable mdt-tmux error", async () => {
  await assert.rejects(
    listSessions(commandReturning("not-json")),
    (error) => error instanceof MdtTmuxError && /returned invalid JSON/.test(error.message),
  );
});

test("listSessions rejects a JSON object instead of a session array", async () => {
  await assert.rejects(
    listSessions(commandReturning("{}")),
    (error) => error instanceof MdtTmuxError && /not a session list/.test(error.message),
  );
});

test("listSessions identifies malformed entries", async () => {
  await assert.rejects(
    listSessions(commandReturning(JSON.stringify([{ ...validSession(), id: "bad" }]))),
    (error) => error instanceof MdtTmuxError && /Session entry 1/.test(error.message),
  );
});

test("listSessions reports a missing remote command with a configuration hint", async () => {
  await assert.rejects(
    listSessions(join(tmpdir(), "missing-mdt-tmux-command")),
    (error) =>
      error instanceof MdtTmuxError &&
      /Cannot find/.test(error.message) &&
      /tmux Command/.test(error.message),
  );
});

test("listSessions includes stderr when the command exits unsuccessfully", async () => {
  await assert.rejects(
    listSessions(commandReturning("", { stderr: "tmux server refused", exitCode: 2 })),
    (error) => error instanceof MdtTmuxError && /tmux server refused/.test(error.message),
  );
});
