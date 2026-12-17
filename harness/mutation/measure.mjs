// One side of the mutation gate (S-QA-060, Isolation), run inside its container by mutation_sandbox.py.
// Runs the test files on the unbroken code, then the mutation run with the files that pass. It only writes files
// under /out, which the harness copies out after it has stopped the container and reads as data.
import { spawnSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { relative } from "node:path";

const CONFIG = "staff-mutation.vitest.config.ts";
const job = JSON.parse(readFileSync("/out/job.json", "utf8"));
const config = (include) => writeFileSync(CONFIG, job.vitest.replace('["@include"]', () => JSON.stringify(include)));
const env = { ...process.env, PATH: `/tool:${process.env.PATH}` };      // for `ps`
const node = (...args) => spawnSync("node", args, { stdio: "inherit", env });

config(job.include);
node("node_modules/vitest/vitest.mjs", "run", "--config", CONFIG, "--reporter=json", "--outputFile=/out/tests.json");
const passing = [];
for (const f of JSON.parse(readFileSync("/out/tests.json", "utf8")).testResults) {
  const all = f.status === "passed" && f.assertionResults.length > 0 && f.assertionResults.every((t) => t.status === "passed");
  if (all) passing.push(relative(process.cwd(), f.name));
}
if (passing.length > 0) {
  config(passing);
  node("/tool/node_modules/@stryker-mutator/core/bin/stryker.js", "run", "/out/stryker.json");
}
