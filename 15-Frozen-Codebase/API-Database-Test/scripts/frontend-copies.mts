// Copies the shared backend files into the MD Gooey frontend, or checks that
// existing copies still match. This repo is the source of truth.
//
//   npm run sync:frontend -- <path-to-md-gooey>    write or overwrite copies
//   npm run check:frontend -- <path-to-md-gooey>   exit 1 if any copy differs
//
// Copies land in <md-gooey>/src/lib/backend/, keeping the relative layout so
// imports between them still resolve.

import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";

const FILES = [
  "src/client/data-api.ts",
  "src/client/mapping.ts",
  "src/schemas/simulation.ts",
];
const TARGET_DIR = join("src", "lib", "backend");
const HEADER =
  "// Copied from the API-Database-Test repo, which is the source of truth.\n" +
  "// Do not edit here: change it there, run its tests, then `npm run sync:frontend`.\n\n";

const [mode, frontendArg] = process.argv.slice(2);
if ((mode !== "sync" && mode !== "check") || !frontendArg) {
  console.error("Usage: node scripts/frontend-copies.mts <sync|check> <path-to-md-gooey>");
  process.exit(2);
}

const repoRoot = resolve(import.meta.dirname, "..");
const frontendRoot = resolve(frontendArg);
if (!existsSync(join(frontendRoot, "package.json"))) {
  console.error(`No package.json in ${frontendRoot}; is this the md-gooey checkout?`);
  process.exit(2);
}

let differences = 0;
for (const file of FILES) {
  const expected = HEADER + readFileSync(join(repoRoot, file), "utf8").replace(/\r\n/g, "\n");
  const target = join(frontendRoot, TARGET_DIR, file.replace(/^src\//, ""));
  const current = existsSync(target) ? readFileSync(target, "utf8").replace(/\r\n/g, "\n") : null;

  if (mode === "sync") {
    mkdirSync(dirname(target), { recursive: true });
    writeFileSync(target, expected);
    console.log(`${current === expected ? "unchanged" : "wrote    "}  ${target}`);
  } else if (current !== expected) {
    differences += 1;
    console.log(`${current === null ? "missing " : "differs "}  ${target}`);
  } else {
    console.log(`in sync   ${target}`);
  }
}

if (differences > 0) {
  console.error(`\n${differences} file(s) out of sync. Run: npm run sync:frontend -- ${frontendArg}`);
  process.exit(1);
}
