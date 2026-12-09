#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const path = require("node:path");

const projectRoot = path.resolve(__dirname, "..");
const manifest = JSON.parse(fs.readFileSync(path.join(projectRoot, "package.json"), "utf8"));
const prefix = process.env.MDT_VSC_COMPANION_ARTIFACT_PREFIX;
if (typeof prefix !== "string" || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(prefix)) {
  throw new Error("MDT_VSC_COMPANION_ARTIFACT_PREFIX must be set to the configured release prefix");
}
if (typeof manifest.name !== "string" || typeof manifest.version !== "string") {
  throw new Error("package.json must declare string name and version fields");
}

const source = path.join(projectRoot, `${manifest.name}-${manifest.version}.vsix`);
const destinationDir = path.join(projectRoot, "dist");
const destination = path.join(destinationDir, `${prefix}-v${manifest.version}-vscode.vsix`);
if (!fs.statSync(source, { throwIfNoEntry: false })?.isFile()) {
  throw new Error(`VSIX package was not produced: ${source}`);
}
fs.mkdirSync(destinationDir, { recursive: true });
if (fs.existsSync(destination)) {
  throw new Error(`refusing to overwrite staged VSIX: ${destination}`);
}
fs.renameSync(source, destination);
process.stdout.write(`Staged ${path.basename(destination)}\n`);
