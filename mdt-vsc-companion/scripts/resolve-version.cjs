#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const path = require("node:path");

const projectRoot = path.resolve(__dirname, "..");
const manifestPath = path.join(projectRoot, "package.json");
const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
const version = manifest.version;
if (typeof version !== "string" || !/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(version)) {
  throw new Error(`package.json must declare a stable x.y.z release version; got ${JSON.stringify(version)}`);
}

const assignment = `MDT_VSC_COMPANION_VERSION=${version}\n`;
if (process.argv[2] === "--write-cmru-vars" && process.argv.length === 3) {
  fs.writeFileSync(path.join(projectRoot, "cmru.vars"), assignment, { mode: 0o600 });
} else if (process.argv.length === 2) {
  process.stdout.write(assignment);
} else {
  throw new Error("usage: node scripts/resolve-version.cjs [--write-cmru-vars]");
}
