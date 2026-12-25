'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { dehuList, main, searchSedeDays, EXIT_ERROR, EXIT_SAME } = require('../gwt_spanish_poller.js');

test('Madrid slices and recursive splits include 29/03/2026 and the autumn clock change exactly once', async () => {
  const old = process.env.TZ;
  process.env.TZ = 'Europe/Madrid';
  try {
    for (const [month, day, change, since] of [[3, 28, '29/03/2026', '31/10/2025'], [10, 23, '25/10/2026', '28/05/2026']]) {
      const today = new Date(2026, month, day);
      const seen = [];
      const format = date => date.toLocaleDateString('en-GB');
      const result = await searchSedeDays(today, 180, 30, async (from, to) => {
        assert.equal(from.getHours(), 0);
        assert.equal(to.getHours(), 0);
        if (from < to) return null; // force every slice to split down to a single day
        assert.equal(+from, +to);
        seen.push(format(from));
        return format(from) === change ? { example: {} } : {};
      });
      assert.equal(result.since, since);
      assert.equal(result.total, 1);
      assert.deepEqual(seen.sort(), Array.from({ length: 180 }, (_, n) => format(new Date(2026, month, day - n))).sort());
    }
  } finally {
    if (old === undefined) delete process.env.TZ;
    else process.env.TZ = old;
  }
});

test('debug files and screenshots replace older copies privately', async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'poller-pages-'));
  const mask = process.umask(0o022);
  t.after(() => { process.umask(mask); fs.rmSync(dir, { recursive: true, force: true }); });
  fs.chmodSync(dir, 0o755);
  fs.writeFileSync(path.join(dir, 'page.html'), 'old');
  const page = { content: async () => 'html', innerText: async () => 'text', screenshot: async () => Buffer.from('shot') };
  page.waitForTimeout = async () => {};
  page.evaluate = async () => ({ rows: [], total: null });
  await dehuList(page, dir, 'page', 0);
  assert.equal(fs.statSync(dir).mode & 0o777, 0o700);
  for (const ext of ['html', 'txt', 'png', 'rows.json']) assert.equal(fs.statSync(path.join(dir, 'page.' + ext)).mode & 0o777, 0o600);
});

test('a failed snapshot replacement leaves the previous JSON intact', async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'poller-state-'));
  const mask = process.umask(0o022);
  const rename = fs.renameSync;
  t.after(() => { fs.renameSync = rename; process.umask(mask); fs.rmSync(dir, { recursive: true, force: true }); });
  const config = path.join(dir, 'config.json');
  const state = path.join(dir, 'state');
  const file = path.join(state, 'example.json');
  fs.mkdirSync(state, { mode: 0o755 });
  fs.writeFileSync(file, '{"id":"previous"}');
  fs.writeFileSync(config, JSON.stringify({ state_dir: state, people: [
    { id: 'example', auth: { kind: 'chrome' }, sede: false, dehu: false },
  ] }));
  fs.renameSync = (src, dest) => {
    if (dest === file) throw new Error('simulated interrupted publication');
    rename(src, dest);
  };
  assert.equal(await main(['--config', config]), EXIT_ERROR);
  assert.equal(JSON.parse(fs.readFileSync(file)).id, 'previous');
  assert.equal(process.umask(), 0o077);
  fs.renameSync = rename;
  assert.equal(await main(['--config', config]), EXIT_SAME);
  assert.equal(JSON.parse(fs.readFileSync(file)).id, 'example');
  assert.equal(fs.statSync(state).mode & 0o777, 0o700);
  assert.deepEqual(fs.readdirSync(state).sort(), ['example.json', 'example.prev.json', 'example.txt']);
  for (const name of fs.readdirSync(state)) assert.equal(fs.statSync(path.join(state, name)).mode & 0o777, 0o600);
});
