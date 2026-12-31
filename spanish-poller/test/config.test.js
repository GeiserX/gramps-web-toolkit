'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { loadConfig, main, EXIT_ERROR } = require('../gwt_spanish_poller.js');

function configFile(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'poller-config-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const file = path.join(dir, 'config.json');
  return (person = {}, timeout_minutes) => {
    fs.writeFileSync(file, JSON.stringify({
      state_dir: path.join(dir, 'state'), timeout_minutes,
      people: [{ id: 'example', auth: { kind: 'chrome' }, ...person }],
    }));
    return file;
  };
}

test('omitted limits take defaults and valid whole days are capped per slice', t => {
  const write = configFile(t);
  const defaults = loadConfig(write());
  assert.equal(defaults.timeout_minutes, 25);
  assert.equal(defaults.people[0].sede_days, 180);
  assert.equal(defaults.people[0].sede_slice_days, 30);
  const cfg = loadConfig(write({ sede_days: '45', sede_slice_days: 500 }, '1'));
  assert.equal(cfg.timeout_minutes, 1);
  assert.equal(cfg.people[0].sede_days, 45);
  assert.equal(cfg.people[0].sede_slice_days, 366);
  assert.equal(loadConfig(write({ sede_slice_days: '7' })).people[0].sede_slice_days, 7);
});

for (const field of ['timeout_minutes', 'sede_days', 'sede_slice_days']) {
  test(field + ' rejects invalid values before applying defaults or caps', t => {
    const write = configFile(t);
    const error = new RegExp(field + ' must be a positive');
    for (const value of [0, -1, 1.5, 366.5, 'abc', true, false, '', ' ', null, '0', '1.5', '1e2',
      '0x10', 'Infinity', '-Infinity', 'NaN', [1], {}, Number.MAX_SAFE_INTEGER + 1]) {
      const file = field === 'timeout_minutes' ? write({}, value) : write({ [field]: value });
      assert.throws(() => loadConfig(file), error, JSON.stringify(value));
    }
    // JSON.stringify maps all three to null. Supply the numbers directly after parsing.
    const file = write();
    const parse = JSON.parse;
    for (const value of [Infinity, -Infinity, NaN]) {
      const stub = t.mock.method(JSON, 'parse', text => {
        const cfg = parse(text);
        (field === 'timeout_minutes' ? cfg : cfg.people[0])[field] = value;
        return cfg;
      });
      assert.throws(() => loadConfig(file), error, String(value));
      stub.mock.restore();
    }
  });
}

test('main returns EXIT_ERROR and names the invalid setting in one line', async t => {
  const mask = process.umask();
  t.after(() => process.umask(mask));
  const file = configFile(t)({}, -1);
  const errors = t.mock.method(console, 'error', () => {});
  assert.equal(await main(['--config', file, '--only', 'unused']), EXIT_ERROR);
  assert.equal(errors.mock.callCount(), 1);
  const [message] = errors.mock.calls[0].arguments;
  assert.ok(message.startsWith('gwt-spanish-poller: ' + file + ': '));
  assert.match(message, /timeout_minutes/);
  assert.doesNotMatch(message, /[\r\n]/);
});

test('CLI prints one diagnostic and exits 2 for bad settings, malformed JSON and missing files', t => {
  const file = configFile(t)({ sede_slice_days: true });
  function check(problem) {
    const result = spawnSync(process.execPath, [path.join(__dirname, '..', 'gwt-spanish-poller'),
      '--config', file, '--only', 'unused'], { encoding: 'utf8' });
    assert.equal(result.status, 2);
    assert.equal(result.stdout, '');
    assert.ok(result.stderr.startsWith('gwt-spanish-poller: ' + file + ': '));
    assert.match(result.stderr, /^[^\r\n]+\n$/);
    assert.match(result.stderr, problem);
  }
  check(/sede_slice_days/);
  fs.writeFileSync(file, '{\n "people":\n bad\n}');
  check(/JSON/);
  fs.unlinkSync(file);
  check(/ENOENT/);
});
