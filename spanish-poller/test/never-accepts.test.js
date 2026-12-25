'use strict';
// The poller never accepts or rejects a notification, and downloads a communication only from an allowed
// sender, only once. A whole poll runs here against a fake browser that writes down every click, whatever
// the poller clicks with, and the list of clicks must be exactly the one below. Every name and id is made up.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const Module = require('node:module');
const { main, EXIT_CHANGED } = require('../gwt_spanish_poller.js');

const WANTED = '000000000000000000a1', SEEN = '000000000000000000a2', OTHER = '000000000000000000a3';
const LISTS = {
  pending: [
    ['Columna ampliable', 'Identificador', 'Concepto', 'Organismo emisor', 'Titular', 'Fecha disposición', 'Tipo de notificación', '', 'Acciones'],
    ['', '', '000000000000000000b1', 'Requerimiento', 'Registro de prueba', '00000000T', '20/11/2026', 'Electrónica', '', 'Aceptar\nRechazar'],
  ],
  done: [
    ['Columna ampliable', 'Identificador', 'Organismo emisor', 'Titular', 'Vínculo', 'Fecha disposición', 'Tipo de notificación', '', 'Estado', 'Acciones'],
    ['', '', '000000000000000000c1', 'Registro de prueba', '00000000T', 'Titular', '09/11/2026', 'Postal', '', 'Aceptada', 'Detalle'],
  ],
  comm: [
    ['Columna ampliable', 'Identificador', 'Concepto', 'Organismo emisor', 'Titular', 'Vínculo', 'Fecha disposición', 'Estado', 'Acciones'],
    ...[[WANTED, 'Registro de prueba'], [SEEN, 'Registro de prueba'], [OTHER, 'Ayuntamiento de prueba']]
      .map(([id, sender]) => ['', '', id, 'Comunicación', sender, '00000000T', 'Titular', '13/11/2026', 'Leída', 'Detalles']),
  ],
};

function fakePage(clicks) {
  let tab = 'home';
  const points = [];
  // Any chain of getBy…/first()/nth() ends in a click that is written down with what it was aimed at.
  const target = (what) => ({
    first: () => target(what), last: () => target(what), nth: () => target(what), filter: () => target(what),
    locator: (s) => target(`${what} ${s}`), getByText: (s) => target(`${what} ${s}`), getByRole: (r, o) => target(`${what} ${(o && o.name) || r}`),
    count: async () => 0,
    click: async () => {
      clicks.push(what);
      if (what === 'Notificaciones pendientes') tab = 'pending';
      if (what === '#pane-button-1') tab = 'done';
      if (what === 'Comunicaciones') tab = 'comm';
    },
  });
  return {
    goto: async () => { tab = 'home'; },
    waitForTimeout: async () => {},
    waitForURL: async () => {},
    waitForResponse: async (match) => {
      const url = 'https://dehu.example/api/v1/communications/x/document';
      if (!match({ url: () => url })) throw new Error('no such answer');
      return { url: () => url, json: async () => ({ mimeType: 'application/pdf', content: Buffer.from('invented').toString('base64') }) };
    },
    innerText: async () => 'Notificaciones pendientes\n1\nNotificaciones realizadas\n1\n',
    url: () => 'https://dehu.example/es/home-view',
    content: async () => '',
    screenshot: async () => {},
    click: async (selector) => { clicks.push(selector); },
    locator: target,
    getByText: (text) => target(String(text)),
    getByRole: (role, options) => target(String((options && options.name) || role)),
    // The table when asked for rows; a point when asked where a button is, remembered for mouse.click.
    evaluate: async (_, arg) => {
      if (!arg) return { rows: LISTS[tab] || [], total: null };
      points.push(`${arg[0]} in ${arg[1] || 'the page'}`);
      return { x: points.length - 1, y: 0 };
    },
    mouse: { click: async (x) => { clicks.push(points[x]); } },
  };
}

async function poll(t, senders) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'poller-clicks-'));
  const clicks = [], load = Module._load;
  t.after(() => { Module._load = load; fs.rmSync(dir, { recursive: true, force: true }); });
  const page = fakePage(clicks);
  const context = {
    pages: () => [page], close: async () => {}, setExtraHTTPHeaders: async () => {},
    newCDPSession: async () => ({ send: async () => ({ userAgent: 'HeadlessChrome' }) }),
  };
  Module._load = (name, ...rest) => (name === 'playwright' ? { chromium: { launchPersistentContext: async () => context } } : load(name, ...rest));
  fs.writeFileSync(path.join(dir, 'p.json'), JSON.stringify({ polled_at: 'a', downloaded_ids: [SEEN] }));
  const config = path.join(dir, 'config.json');
  fs.writeFileSync(config, JSON.stringify({
    state_dir: dir, download_senders: senders, people: [{ id: 'p', sede: false, auth: { kind: 'pkcs12', pfx: 'none.p12' } }],
  }));
  const code = await main(['--config', config]);
  return { code, clicks, state: JSON.parse(fs.readFileSync(path.join(dir, 'p.json'), 'utf8')) };
}

const LISTING = ['Notificaciones pendientes', '#pane-button-1', 'Comunicaciones'];

test('a poll with a pending notification clicks the three tabs and nothing else', async (t) => {
  const { code, clicks, state } = await poll(t, []);
  assert.deepStrictEqual(state.dehu.pending.map(n => n.id), ['000000000000000000b1'], 'the notification must be on the page');
  assert.deepStrictEqual(clicks, LISTING);
  assert.strictEqual(code, EXIT_CHANGED);
});

test('only a new communication from an allowed sender is opened and downloaded', async (t) => {
  const { clicks, state } = await poll(t, ['registro de prueba']);
  assert.strictEqual(state.dehu.communications.length, 3);
  assert.deepStrictEqual(clicks, [...LISTING, 'Comunicaciones', `^Detalles?$ in ${WANTED}`, '^Ver documentos$ in the page']);
  assert.deepStrictEqual(state.downloaded.map(f => path.basename(f)), [`2026-11-13-${WANTED}.pdf`]);
  assert.deepStrictEqual(state.downloaded_ids, [SEEN, WANTED]);
});
