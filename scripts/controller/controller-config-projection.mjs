// Shared reader for Node consumers of the typed controller configuration
// (`agctl-controller-config/1`, produced by `agctl.controller_config_main`).
//
// One evaluator: agctl's `controller_config.snapshot` (wheel `controller.defaults.toml` < one
// host `controller.toml` < caller env). Node never re-reads `.env.controller` or the retired
// `context-policy.json`: it spawns the stdlib-only projection entry with `python3 -I` and the
// checkout's `agctl/src` on sys.path (the bootstrap one-liner keeps `-I` isolation), checks the
// producer's exit status FIRST, and asserts the schema string and version before any consumer
// reads a field.
//
// Three sources, in order:
//   1. `AGCTL_CONTROLLER_CONFIG_JSON` — a path to a projection document (tests, pinned hosts);
//   2. the checkout's `agctl/src` (resolved from this module's REAL path: `scripts/controller`
//      -> `../../agctl/src`; a symlinked install such as ~/.pi/agent/extensions resolves to
//      the repo file), spawned fresh and cached once per process;
//   3. `controller-config.json` beside this module — the DEPLOYED tree's build-time projection
//      (wheel defaults only; `build-deploy-tree.sh` generates it from a clean environment).
// An absent/malformed producer is a refusal with the path named, never a silent default.
import { readFileSync, realpathSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export const PROJECTION_SCHEMA = "agctl-controller-config/1";
export const PROJECTION_SCHEMA_VERSION = 1;

// The same one-liner build-deploy-tree.sh runs. sys.argv[1] is the agctl/src directory.
const BOOTSTRAP =
	"import sys; sys.path.insert(0, sys.argv[1]); from agctl.controller_config_main import main; raise SystemExit(main(sys.argv[2:], sys.stdout))";

function moduleDir() {
	try {
		return dirname(realpathSync(fileURLToPath(import.meta.url)));
	} catch {
		return dirname(fileURLToPath(import.meta.url));
	}
}

export function assertProjection(doc, origin) {
	if (doc === null || typeof doc !== "object" || Array.isArray(doc)) {
		throw new Error(`controller configuration projection: ${origin} is not a JSON object`);
	}
	if (doc.schema !== PROJECTION_SCHEMA || doc.schema_version !== PROJECTION_SCHEMA_VERSION) {
		throw new Error(
			`controller configuration projection: ${origin} has schema ${JSON.stringify(doc.schema)} version ${JSON.stringify(doc.schema_version)}, expected ${PROJECTION_SCHEMA} version ${PROJECTION_SCHEMA_VERSION}`,
		);
	}
	if (doc.fields === null || typeof doc.fields !== "object" || Array.isArray(doc.fields)) {
		throw new Error(`controller configuration projection: ${origin} has no fields object`);
	}
	return doc;
}

function parseProjection(text, origin) {
	let doc;
	try {
		doc = JSON.parse(text);
	} catch (error) {
		throw new Error(`controller configuration projection: ${origin} is not valid JSON: ${error.message}`);
	}
	return assertProjection(doc, origin);
}

function readProjectionFile(file) {
	let text;
	try {
		text = readFileSync(file, "utf8");
	} catch (error) {
		throw new Error(`controller configuration projection: cannot read ${file}: ${error.message}`);
	}
	return parseProjection(text, file);
}

function spawnProjection(agctlSrc) {
	const result = spawnSync("python3", ["-I", "-c", BOOTSTRAP, agctlSrc], {
		encoding: "utf8",
		env: process.env,
		maxBuffer: 16 * 1024 * 1024,
		timeout: 60_000,
	});
	if (result.error) {
		throw new Error(`controller configuration projection: cannot run python3 for ${agctlSrc}: ${result.error.message}`);
	}
	if (result.status !== 0) {
		const detail = String(result.stderr ?? "").trim() || `exit status ${result.status}`;
		throw new Error(`controller configuration projection: producer at ${agctlSrc} failed: ${detail}`);
	}
	return parseProjection(result.stdout, `producer at ${agctlSrc}`);
}

function resolveProjection() {
	const env = process.env;
	const override = env["AGCTL_CONTROLLER_CONFIG_JSON"];
	if (override !== undefined && override !== "") {
		return { doc: readProjectionFile(override), origin: override };
	}
	const dir = moduleDir();
	const srcOverride = env["AGCTL_SRC"];
	const srcCandidates = [];
	if (srcOverride !== undefined && srcOverride !== "") srcCandidates.push(srcOverride);
	srcCandidates.push(join(dir, "..", "..", "agctl", "src"));
	for (const candidate of srcCandidates) {
		if (existsFile(join(candidate, "agctl", "controller_config_main.py"))) {
			return { doc: spawnProjection(candidate), origin: `producer ${candidate}` };
		}
	}
	const deployed = join(dir, "controller-config.json");
	if (existsFile(deployed)) {
		return { doc: readProjectionFile(deployed), origin: deployed };
	}
	throw new Error(
		`controller configuration projection: no agctl/src (tried ${srcCandidates.join(", ")}) and no deployed controller-config.json at ${deployed}`,
	);
}

function existsFile(file) {
	try {
		readFileSync(file, { encoding: "utf8", flag: "r" });
		return true;
	} catch {
		return false;
	}
}

let cached = null;

// The validated projection document, plus the origin it was read from. Cached once per process:
// every consumer module import shares ONE producer spawn.
export function controllerConfigProjection() {
	if (cached === null) cached = resolveProjection();
	return cached;
}

// A field's value by snapshot key (`context.controller.force_tokens`, `context.worker.soft_tokens`,
// `context.texts.how`, ...). Returns `undefined` when the key is absent so the caller's own
// type check reports it (a missing value must never read as a default).
export function projectionFieldValue(doc, key) {
	const item = doc.fields[key];
	if (item === undefined || item === null || typeof item !== "object") return undefined;
	if (item.present === false) return undefined;
	return item.value;
}
