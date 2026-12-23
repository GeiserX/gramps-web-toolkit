import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const reporter = fileURLToPath(new URL('./ci-test-reporter.mjs', import.meta.url));
const root = mkdtempSync(join(tmpdir(), 'poller-ci-contract-'));
const noCases = /no spanish-poller test cases passed/;
const passing = 'require("node:test")("fixture passes", () => {});';
const skipped = 'require("node:test")("fixture skipped", { skip: true }, () => {});';
const failing = 'require("node:test")("second file fails", () => { throw Error("fixture"); });';

function check(name, sources, expectedStatus, expectedOutput) {
  const cwd = join(root, name);
  mkdirSync(join(cwd, 'test'), { recursive: true });
  for (const [index, source] of sources.entries()) {
    writeFileSync(join(cwd, 'test', `case-${index}.test.cjs`), source);
  }
  const result = spawnSync(process.execPath, ['--test', `--test-reporter=${reporter}`], {
    cwd, encoding: 'utf8', timeout: 10_000,
  });
  if (result.error) throw result.error;
  const output = result.stdout + result.stderr;
  assert.equal(result.status, expectedStatus, `${name}: ${output}`);
  assert.match(output, expectedOutput, name);
  console.log(`${name}: exit ${result.status}`);
}

try {
  check('no-files', [], 1, noCases);
  check('empty-file', [''], 1, noCases);
  check('all-skipped', [skipped], 1, noCases);
  check('one-case-passes', [passing], 0, /^# pass 1$/m);
  check('second-file-fails', [passing, failing], 1, /^not ok \d+ - second file fails$/m);
} finally {
  rmSync(root, { recursive: true, force: true });
}
