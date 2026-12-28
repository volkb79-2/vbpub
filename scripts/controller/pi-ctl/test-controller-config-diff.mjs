// tests for controller-config-projection.mjs (the shared Node reader of the typed
// controller configuration, `agctl-controller-config/1`). Each case runs in a FRESH node
// process: the module caches its projection once per process, and the deployed-fallback
// case must import a copy of the module placed in a temp tree with no agctl/src beside it.
import { strict as assert } from "node:assert";
import { spawnSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const MODULE = join(HERE, "..", "controller-config-projection.mjs");

const PROBE = `
import { pathToFileURL } from "node:url";
const mod = await import(pathToFileURL(process.argv[1]).href);
try {
  const out = mod.controllerConfigProjection();
  process.stdout.write(JSON.stringify({ ok: true, origin: out.origin, doc: out.doc }));
} catch (error) {
  process.stdout.write(JSON.stringify({ ok: false, error: String(error && error.message) }));
}
`;

const DOC = {
	schema: "agctl-controller-config/1",
	schema_version: 1,
	fields: {
		"context.controller.force_tokens": { value: 300000, present: true, env: null },
		"context.controller.force_grace_calls": { value: 15, present: true, env: null },
		"context.worker.soft_tokens": { value: 220000, present: true, env: null },
		"context.texts.how": { value: "to yield", present: true, env: null },
		"absent.key": { value: null, present: false, env: null },
	},
	derivations: [],
};

function probe(modulePath, env = {}) {
	const clean = {
		PATH: process.env.PATH ?? "/usr/bin:/bin",
		...env,
	};
	for (const key of ["AGCTL_CONTROLLER_CONFIG_JSON", "AGCTL_SRC", "AGCTL_CONTROLLER_TOML", "XDG_CONFIG_HOME"]) {
		if (!(key in env)) delete clean[key];
	}
	const done = spawnSync(process.execPath, ["--input-type=module", "-e", PROBE, modulePath], {
		encoding: "utf8",
		env: clean,
		timeout: 60_000,
	});
	assert.equal(done.status, 0, `probe exited ${done.status}: ${done.stderr}`);
	return JSON.parse(done.stdout);
}

function tempRoot(prefix) {
	const root = mkdtempSync(join(tmpdir(), `controller-config-diff-${prefix}-`));
	mkdirSync(join(root, "home"), { recursive: true });
	mkdirSync(join(root, "xdg"), { recursive: true });
	return root;
}

function cleanEnv(root, extra = {}) {
	return {
		HOME: join(root, "home"),
		XDG_CONFIG_HOME: join(root, "xdg"),
		...extra,
	};
}

test("the checkout module spawns the python producer and returns the schema-versioned projection", () => {
	const root = tempRoot("producer");
	try {
		const got = probe(MODULE, cleanEnv(root));
		assert.equal(got.ok, true, got.error);
		assert.equal(got.doc.schema, "agctl-controller-config/1");
		assert.equal(got.doc.schema_version, 1);
		assert.match(got.origin, /^producer .*\/agctl\/src$/);
		assert.equal(got.doc.fields["context.controller.force_tokens"].value, 300000);
		assert.equal(got.doc.fields["context.worker.soft_tokens"].value, 220000);
		assert.equal(typeof got.doc.fields["context.texts.how"].value, "string");
	} finally {
		rmSync(root, { recursive: true, force: true });
	}
});

test("AGCTL_CONTROLLER_CONFIG_JSON overrides the producer and the origin names the file", () => {
	const root = tempRoot("env-override");
	try {
		const file = join(root, "projection.json");
		writeFileSync(file, JSON.stringify(DOC));
		// AGCTL_SRC points at a nonexistent tree: the override must win BEFORE any source lookup.
		const got = probe(MODULE, cleanEnv(root, {
			AGCTL_CONTROLLER_CONFIG_JSON: file,
			AGCTL_SRC: join(root, "no-such-src"),
		}));
		assert.equal(got.ok, true, got.error);
		assert.equal(got.origin, file);
		assert.deepEqual(got.doc, DOC);
	} finally {
		rmSync(root, { recursive: true, force: true });
	}
});

test("a wrong schema or schema_version in the override file is refused with the schema message", () => {
	const root = tempRoot("schema-refusal");
	try {
		for (const [name, mutate, pattern] of [
			["wrong-schema", (d) => { d.schema = "agctl-controller-config/2"; }, /expected agctl-controller-config\/1 version 1/],
			["wrong-version", (d) => { d.schema_version = 2; }, /expected agctl-controller-config\/1 version 1/],
			["missing-fields", (d) => { delete d.fields; }, /has no fields object/],
		]) {
			const file = join(root, `${name}.json`);
			const doc = JSON.parse(JSON.stringify(DOC));
			mutate(doc);
			writeFileSync(file, JSON.stringify(doc));
			const got = probe(MODULE, cleanEnv(root, { AGCTL_CONTROLLER_CONFIG_JSON: file }));
			assert.equal(got.ok, false, `${name} must refuse`);
			assert.match(got.error, pattern, name);
			assert.ok(got.error.includes(file), `${name} names its origin: ${got.error}`);
		}
		const invalid = join(root, "invalid.json");
		writeFileSync(invalid, "{not json");
		const got = probe(MODULE, cleanEnv(root, { AGCTL_CONTROLLER_CONFIG_JSON: invalid }));
		assert.equal(got.ok, false);
		assert.match(got.error, /is not valid JSON/);
		const absent = join(root, "absent.json");
		const missing = probe(MODULE, cleanEnv(root, { AGCTL_CONTROLLER_CONFIG_JSON: absent }));
		assert.equal(missing.ok, false);
		assert.match(missing.error, /cannot read/);
	} finally {
		rmSync(root, { recursive: true, force: true });
	}
});

test("a NON-ZERO producer exit status refuses and names the producer stderr, even with JSON-ish stdout", () => {
	const root = tempRoot("producer-fail");
	try {
		const fakeSrc = join(root, "fakesrc");
		mkdirSync(join(fakeSrc, "agctl"), { recursive: true });
		// A regular package (__init__.py): a namespace dir would lose to any installed agctl.
		writeFileSync(join(fakeSrc, "agctl", "__init__.py"), "");
		writeFileSync(
			join(fakeSrc, "agctl", "controller_config_main.py"),
			"import sys\nprint('{\"schema\": \"agctl-controller-config/1\"}')\nsys.stderr.write('controller-config-projection: boom refusal\\n')\nraise SystemExit(2)\n",
		);
		const got = probe(MODULE, cleanEnv(root, { AGCTL_SRC: fakeSrc }));
		assert.equal(got.ok, false, "a refused producer must not be parsed as configuration");
		assert.match(got.error, /producer at .*fakesrc failed: controller-config-projection: boom refusal/);
	} finally {
		rmSync(root, { recursive: true, force: true });
	}
});

test("with no agctl/src and no deployed JSON, the module refuses naming every tried path", () => {
	const root = tempRoot("missing-producer");
	try {
		const bin = join(root, "tree", "bin");
		mkdirSync(bin, { recursive: true });
		const copy = join(bin, "controller-config-projection.mjs");
		copyFileSync(MODULE, copy);
		const bogus = join(root, "bogus-src");
		const got = probe(copy, cleanEnv(root, { AGCTL_SRC: bogus }));
		assert.equal(got.ok, false);
		assert.match(got.error, /no agctl\/src \(tried /);
		assert.ok(got.error.includes(bogus), `the AGCTL_SRC candidate is named: ${got.error}`);
		assert.match(got.error, /no deployed controller-config\.json at /);
		assert.ok(got.error.includes(join(bin, "controller-config.json")));
		// Unset AGCTL_SRC tries the module-relative checkout path instead.
		const relative = probe(copy, cleanEnv(root));
		assert.equal(relative.ok, false);
		assert.match(relative.error, /no agctl\/src \(tried /);
	} finally {
		rmSync(root, { recursive: true, force: true });
	}
});

test("a deployed tree with no agctl/src falls back to controller-config.json beside the module", () => {
	const root = tempRoot("deployed-fallback");
	try {
		const bin = join(root, "tree", "bin");
		mkdirSync(bin, { recursive: true });
		const copy = join(bin, "controller-config-projection.mjs");
		copyFileSync(MODULE, copy);
		const deployed = join(bin, "controller-config.json");
		writeFileSync(deployed, JSON.stringify(DOC));
		// No agctl/src in the tree and no AGCTL_SRC override: the deployed fallback decides.
		const got = probe(copy, cleanEnv(root));
		assert.equal(got.ok, true, got.error);
		assert.equal(got.origin, deployed);
		assert.deepEqual(got.doc, DOC);
	} finally {
		rmSync(root, { recursive: true, force: true });
	}
});

test("projectionFieldValue reads present values and returns undefined for absent ones", async () => {
	const mod = await import(new URL("../controller-config-projection.mjs", import.meta.url).href);
	const doc = DOC;
	assert.equal(mod.projectionFieldValue(doc, "context.controller.force_tokens"), 300000);
	assert.equal(mod.projectionFieldValue(doc, "absent.key"), undefined);
	assert.equal(mod.projectionFieldValue(doc, "never.declared"), undefined);
	assert.equal(mod.PROJECTION_SCHEMA, "agctl-controller-config/1");
	assert.equal(mod.PROJECTION_SCHEMA_VERSION, 1);
	assert.throws(() => mod.assertProjection([], "x"), /is not a JSON object/);
});
