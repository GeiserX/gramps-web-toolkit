'use strict';
// The poller never accepts or rejects a notification, and downloads a communication only from an allowed
// sender, only once. A whole poll runs here against a fake browser with a small DOM behind it. The browser
// writes down every act: a click by locator, by mouse or inside evaluate(), a request, a page it opens. The
// list of acts must be exactly the one below. The poller's callbacks run for real against that DOM, and
// whatever the fake does not model is written down too, so a new way to act cannot pass unseen.
// Every name and id is made up.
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

// What the code under test holds is wrapped, so the use of anything the fake does not have is an act as well.
// Symbols and the names a promise or JSON looks for are not a use.
const PROBES = new Set(['then', 'toJSON', 'constructor']);
function strict(name, object, acts) {
  const refuse = (what) => { acts.push(`not modelled: ${what}`); throw new Error(`the fake browser has no ${what}`); };
  return new Proxy(object, {
    get: (o, key) => (key in o || typeof key === 'symbol' || PROBES.has(key) ? o[key] : refuse(`${name}.${key}`)),
    set: (o, key) => refuse(`${name}.${key} =`),
  });
}

const flat = (s) => String(s).replace(/\s+/g, ' ').trim();

// An element: a tag, its own text or its children, and maybe a shadow root. `onClick` moves the page, and
// `drawn` maps every element to what is inside it, shadow root included. Its order gives each element a height of
// its own on the page, so a mouse click finds the one drawn there.
function element(acts, drawn, tag, content, { id = '', className = '', shadow = null, onClick = () => {}, act = null } = {}) {
  const children = Array.isArray(content) ? content : [];
  const own = Array.isArray(content) ? null : content;
  const under = (list) => list.flatMap(c => [c, ...under(c.children)]);
  const el = {
    tagName: tag.toUpperCase(), id, className, children,
    shadowRoot: shadow && strict('shadowRoot', { querySelectorAll: (s) => under(shadow).filter(matcher(s, acts)) }, acts),
    get innerText() { return own ?? children.map(c => c.innerText).join('\n'); },
    get textContent() { return own ?? children.map(c => c.textContent).join(''); },
    querySelectorAll: (s) => under(children).filter(matcher(s, acts)),
    scrollIntoView: () => {},
    getBoundingClientRect: () => ({ x: 0, y: 10 * [...drawn.keys()].indexOf(proxy), width: 10, height: 10 }),
    click: () => { acts.push(act || flat(el.innerText)); onClick(); },
    dispatchEvent: (event) => { acts.push(`${event.type} event on ${act || flat(el.innerText)}`); },
    remove: () => { if (tag !== 'app-chat-bot-view') acts.push(`removed ${tag}`); },
  };
  const proxy = strict(tag, el, acts);
  drawn.set(proxy, [...children, ...(shadow || [])]);
  return proxy;
}
// The selectors the poller uses: *, tag, #id, .class.
function matcher(selector, acts) {
  const m = /^(?:(\*)|([a-z][\w-]*)|#([\w-]+)|\.([\w-]+))$/.exec(selector);
  if (!m) { acts.push(`not modelled: selector ${selector}`); throw new Error(`the fake browser cannot read ${selector}`); }
  return (el) => Boolean(m[1]) || (m[2] && el.tagName === m[2].toUpperCase()) || (m[3] && el.id === m[3])
    || Boolean(m[4] && el.className.split(' ').includes(m[4]));
}

function fakePage(acts) {
  const drawn = new Map();
  let view = 'home';
  const make = (tag, content, options) => element(acts, drawn, tag, content, options);
  const row = (cells) => {
    const id = cells[2];
    const last = cells.at(-1).split('\n').map(label => make('button', label, {
      act: `${label} in ${id}`, onClick: () => { if (label === 'Detalles') view = 'detail'; },
    }));
    return make('tr', [...cells.slice(0, -1).map(c => make('td', c)), make('td', last)]);
  };
  const tabs = [
    make('span', 'Notificaciones pendientes', { onClick: () => { view = 'pending'; } }),
    make('span', 'Notificaciones realizadas', { id: 'pane-button-1', onClick: () => { view = 'done'; } }),
    make('span', 'Comunicaciones', { onClick: () => { view = 'comm'; } }),
  ];
  // Like DEHú, the lists sit inside a web component. The chat bot is there because the poller removes it.
  const inside = (content) => [make('html', [make('body', [
    ...tabs, make('app-chat-bot-view', ''), make('app-list', [], { shadow: content }),
  ])])];
  const views = { home: inside([]), detail: inside([make('button', 'Ver documentos')]) };
  for (const [key, [header, ...rows]] of Object.entries(LISTS)) {
    views[key] = inside([make('table', [make('tr', header.map(c => make('th', c))), ...rows.map(row)])]);
  }
  const shown = () => views[view];
  // Locators read through shadow roots, as Playwright's do, and so does a locator inside a locator.
  const deep = (list) => list.flatMap(el => [el, ...deep(drawn.get(el))]);
  const below = (list) => [...new Set(deep(list.flatMap(el => drawn.get(el))))];
  const textMatch = (want, exact) => (el) => (want instanceof RegExp ? want.test(flat(el.innerText))
    : exact ? flat(el.innerText) === want : flat(el.innerText).toLowerCase().includes(want.toLowerCase()));
  const byText = (list, want, { exact = false } = {}) => {
    const hits = list.filter(textMatch(want, exact));
    return hits.filter(el => !below([el]).some(c => hits.includes(c)));
  };
  const byRole = (list, role, { name = '', exact = false } = {}) =>
    list.filter(el => el.tagName === role.toUpperCase()).filter(textMatch(name, exact));
  // A look that finds nothing is an act: the page is a full one, so either the poller now looks for something new, or
  // the fake lacks it, and then a click that waits for it would never be seen.
  const look = (find) => {
    const found = find();
    if (!found.length) acts.push('looked for an element that is not there');
    return found;
  };
  const locate = (find) => strict('locator', {
    first: () => locate(() => find().slice(0, 1)), last: () => locate(() => find().slice(-1)),
    nth: (n) => locate(() => find().slice(n, n + 1)),
    filter: ({ hasText = '' } = {}) => locate(() => find().filter(textMatch(hasText, false))),
    locator: (s) => locate(() => below(find()).filter(matcher(s, acts))),
    getByText: (want, o) => locate(() => byText(below(find()), want, o)),
    getByRole: (role, o) => locate(() => byRole(below(find()), role, o)),
    count: async () => look(find).length,
    isVisible: async () => look(find).length > 0,
    innerText: async () => look(find)[0].innerText,
    click: async () => {
      const [el] = look(find);
      if (!el) throw new Error('Timeout: no element to click');
      el.click();
    },
  }, acts);
  const document = strict('document', {
    querySelectorAll: (s) => shown().flatMap(el => [el, ...el.querySelectorAll('*')]).filter(matcher(s, acts)),
  }, acts);
  class Event { constructor(type) { this.type = type; } }
  // A callback of evaluate() is rebuilt from its source, as in a real browser, with the page's own globals. One that
  // fails is an act too: the poller may swallow the error, and what the callback was after would stay unseen.
  const globals = {
    document, Event, MouseEvent: Event, PointerEvent: Event, KeyboardEvent: Event,
    location: strict('location', {}, acts), navigator: strict('navigator', {}, acts),
    fetch: async (url) => { acts.push(`request to ${url}`); return {}; },
    XMLHttpRequest: class { open(method, url) { acts.push(`request to ${url}`); } send() {} },
  };
  globals.window = globals.self = globals.globalThis = strict('window', { ...globals }, acts);
  const answer = 'https://dehu.example/api/v1/communications/x/document';
  return strict('page', {
    goto: async (url) => { acts.push(`open ${url}`); view = 'home'; },
    waitForTimeout: async () => {},
    waitForURL: async (rx) => { if (!rx.test(view === 'detail' ? '/communication-detail/' : '/')) throw new Error('not there'); },
    waitForResponse: async (match) => {
      if (!match({ url: () => answer })) throw new Error('no such answer');
      return { url: () => answer, json: async () => ({ mimeType: 'application/pdf', content: Buffer.from('invented').toString('base64') }) };
    },
    innerText: async () => 'Notificaciones pendientes\n1\nNotificaciones realizadas\n1\n',
    url: () => 'https://dehu.example/es/home-view',
    content: async () => '',
    screenshot: async () => {},
    click: async (selector) => locate(() => deep(shown()).filter(matcher(selector, acts))).click(),
    locator: (selector) => locate(() => deep(shown()).filter(matcher(selector, acts))),
    getByText: (want, o) => locate(() => byText(deep(shown()), want, o)),
    getByRole: (role, o) => locate(() => byRole(deep(shown()), role, o)),
    evaluate: async (callback, arg) => {
      try {
        return await new Function(...Object.keys(globals), `return (${callback});`)(...Object.values(globals))(arg);
      } catch (e) {
        acts.push(`evaluate failed: ${e.message}`);
        throw e;
      }
    },
    mouse: strict('mouse', {
      click: async (x, y) => {
        const el = [...drawn.keys()][Math.floor(y / 10)];
        if (!el || !deep(shown()).includes(el)) acts.push(`click on nothing at ${x},${y}`);
        else el.click();
      },
    }, acts),
  }, acts);
}

async function poll(t, senders) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'poller-acts-'));
  const acts = [], load = Module._load;
  t.after(() => { Module._load = load; fs.rmSync(dir, { recursive: true, force: true }); });
  const page = fakePage(acts);
  const context = strict('context', {
    pages: () => [page], close: async () => {}, setExtraHTTPHeaders: async () => {},
    newCDPSession: async () => strict('session', {
      send: async (method) => {
        // The two calls that name the browser. Anything else over devtools could click.
        if (!['Browser.getVersion', 'Network.setUserAgentOverride'].includes(method)) acts.push(`devtools ${method}`);
        return { userAgent: 'HeadlessChrome' };
      },
    }, acts),
  }, acts);
  Module._load = (name, ...rest) => (name === 'playwright' ? { chromium: { launchPersistentContext: async () => context } } : load(name, ...rest));
  fs.writeFileSync(path.join(dir, 'p.json'), JSON.stringify({ polled_at: 'a', downloaded_ids: [SEEN] }));
  const config = path.join(dir, 'config.json');
  fs.writeFileSync(config, JSON.stringify({
    state_dir: dir, download_senders: senders, people: [{ id: 'p', sede: false, auth: { kind: 'pkcs12', pfx: 'none.p12' } }],
  }));
  const code = await main(['--config', config]);
  return { code, acts, state: JSON.parse(fs.readFileSync(path.join(dir, 'p.json'), 'utf8')) };
}

const HOME = 'open https://dehu.redsara.es/es/home-view', START = 'open https://dehu.redsara.es/';
const LISTING = [START, 'Notificaciones pendientes', 'Notificaciones realizadas', HOME, 'Comunicaciones'];
const PENDING = '000000000000000000b1';

test('a poll with a pending notification clicks the three tabs and nothing else', async (t) => {
  const { code, acts, state } = await poll(t, []);
  assert.deepStrictEqual(state.dehu.pending.map(n => n.id), [PENDING], 'the notification must be on the page');
  assert.deepStrictEqual(acts, LISTING);
  assert.strictEqual(code, EXIT_CHANGED);
});

test('only a new communication from an allowed sender is opened and downloaded', async (t) => {
  const { acts, state } = await poll(t, ['registro de prueba']);
  assert.strictEqual(state.dehu.communications.length, 3);
  assert.deepStrictEqual(acts, [...LISTING, HOME, 'Comunicaciones', `Detalles in ${WANTED}`, 'Ver documentos']);
  assert.deepStrictEqual(state.downloaded.map(f => path.basename(f)), [`2026-11-13-${WANTED}.pdf`]);
  assert.deepStrictEqual(state.downloaded_ids, [SEEN, WANTED]);
});

// The two tests above are worth something only if the fake writes down a click however it is made.
const inPage = (act) => (page) => page.evaluate(act);
const WAYS = {
  'a locator': (page) => page.getByText('Aceptar').first().click(),
  'a locator, only when count() finds the button': async (page) => {
    const button = page.getByRole('button', { name: 'Aceptar' });
    if (await button.count() > 0) await button.first().click();
  },
  'a locator inside the body, only when count() finds the button': async (page) => {
    const button = page.locator('body').getByText('Aceptar');
    if (await button.count() > 0) await button.first().click();
  },
  'a locator inside the web component': (page) => page.locator('app-list').getByRole('button', { name: 'Aceptar' }).click(),
  'a look for a button the page does not have': async (page) => {
    if (await page.getByRole('link', { name: 'Aceptar' }).count() > 0) throw new Error('there is no link');
  },
  'a locator inside the row': (page) => page.locator('tr').getByText('Aceptar', { exact: true }).click(),
  'click() inside evaluate()': inPage(() => {
    const visit = (root) => {
      for (const el of root.querySelectorAll('*')) {
        if (el.tagName === 'BUTTON' && el.textContent === 'Aceptar') el.click();
        if (el.shadowRoot) visit(el.shadowRoot);
      }
    };
    visit(document);
  }),
  'an event inside evaluate()': inPage(() => {
    for (const host of document.querySelectorAll('app-list')) {
      for (const el of host.shadowRoot.querySelectorAll('button')) if (el.innerText === 'Aceptar') el.dispatchEvent(new MouseEvent('click'));
    }
  }),
  'the mouse, at the point the page gives': async (page) => {
    const at = await page.evaluate(() => {
      const [host] = document.querySelectorAll('app-list');
      const b = [...host.shadowRoot.querySelectorAll('button')].find(el => el.innerText === 'Aceptar').getBoundingClientRect();
      return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
    });
    await page.mouse.click(at.x, at.y);
  },
  'a request from the page': inPage(() => fetch('/api/Aceptar', { method: 'POST' })),
  'a key press, which the fake does not model': (page) => page.keyboard.press('Aceptar'),
  'a DOM call the fake does not model': inPage(() => document.querySelectorAll('app-list')[0].shadowRoot.querySelector('button').click()),
};
for (const [way, accept] of Object.entries(WAYS)) {
  test(`the fake browser writes down ${way}`, async () => {
    const acts = [], page = fakePage(acts);
    await page.getByText('Notificaciones pendientes', { exact: true }).click();
    await Promise.resolve().then(() => accept(page)).catch(() => {});  // the poller may swallow the error too
    assert.match(acts.slice(1).join(', '), /Aceptar|not modelled|not there/);
  });
}
