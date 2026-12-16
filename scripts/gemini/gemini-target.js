'use strict';
// Some Chrome profiles expose an authorized Gemini target that Playwright
// omitted from context.pages(). Stay inside the same approved connection.
const fail = (message) => {
  throw Object.assign(new Error(message), { publicMessage: message });
};

function pageScope(url) {
  if (typeof url !== 'string' || !url.startsWith('https://gemini.google.com/')) return 'outside';
  const u = new URL(url);
  if (/^\/(?:u\/\d+\/)?app\/?$/.test(u.pathname)) return 'new';
  if (/^\/(?:u\/\d+\/)?app\/[a-z0-9_-]+\/?$/i.test(u.pathname)) return 'conversation';
  return 'outside';
}

function homeURL(url) {
  if (pageScope(url) === 'outside') fail('No Gemini app page.');
  const source = new URL(url);
  const home = new URL(source.pathname.replace(/(\/app)(?:\/[\w-]+)?\/?$/, '$1'), source.origin);
  const language = source.searchParams.get('hl');
  if (language && /^[a-zA-Z-]{2,16}$/.test(language)) home.searchParams.set('hl', language);
  return home.href;
}

async function browserHomes(browser, kind = 'new') {
  if (!['new', 'conversation'].includes(kind)) fail('Unexpected page scope.');
  const session = await browser.newBrowserCDPSession();
  try {
    const result = await session.send('Target.getTargets', {
      filter: [{ type: 'page' }, { exclude: true }],
    });
    const homes = result.targetInfos.filter(
      (t) => t.type === 'page' && !t.subtype && pageScope(t.url) === kind
    );
    return {
      contexts: new Set(homes.map((t) => t.browserContextId)).size,
      pages: homes.map((t) => new GeminiTarget(browser, t)),
    };
  } finally {
    await session.detach().catch(() => {});
  }
}

class GeminiTarget {
  #browser;
  #id;
  #context;
  #url;
  constructor(browser, info) {
    if (info.type !== 'page' || info.subtype || pageScope(info.url) === 'outside')
      fail('Expected a Gemini app page.');
    this.#browser = browser;
    this.#id = info.targetId;
    this.#context = info.browserContextId;
    this.#url = info.url;
  }
  url() {
    return this.#url;
  }
  isClosed() {
    return !this.#browser.isConnected();
  }
  sameAccountRoute(page) {
    return (
      this.#context === page.#context &&
      new URL(homeURL(page.url())).pathname === new URL(homeURL(this.url())).pathname
    );
  }
  // Only create a home in the previously verified browser context. The
  // returned predicate also pins the exact target before any input is sent.
  async openHome() {
    if (!this.#context || pageScope(this.#url) !== 'conversation') fail('Missing source context.');
    const session = await this.#browser.newBrowserCDPSession();
    try {
      const { targetInfo: source } = await session.send('Target.getTargetInfo', { targetId: this.#id });
      if (
        source.url !== this.#url ||
        source.browserContextId !== this.#context ||
        source.type !== 'page' ||
        source.subtype
      )
        fail('Source conversation changed.');
      const url = homeURL(this.#url);
      const { targetId } = await session
        .send('Target.createTarget', { url, browserContextId: this.#context })
        .catch(() =>
          fail(
            'Chrome did not open a new chat in the verified context. Check the browser before retrying.'
          )
        );
      if (!targetId) fail('No new page ID returned.');
      return (page) =>
        page.#id === targetId &&
        page.#context === this.#context &&
        new URL(homeURL(page.url())).pathname === new URL(url).pathname;
    } finally {
      await session.detach().catch(() => {});
    }
  }

  async use(work) {
    const session = await this.#browser.newBrowserCDPSession();
    let sid,
      seq = 0;
    const pending = new Map(),
      listeners = new Map();
    const receive = (event) => {
      if (!sid || event.sessionId !== sid) return;
      const msg = JSON.parse(event.message);
      const callback = pending.get(msg.id);
      if (callback) callback(msg);
      else if (listeners.has(msg.method)) listeners.get(msg.method)(msg.params);
    };
    const check = async () => {
      const { targetInfo: t } = await session.send('Target.getTargetInfo', { targetId: this.#id });
      if (
        t.targetId !== this.#id ||
        t.browserContextId !== this.#context ||
        t.type !== 'page' ||
        t.subtype ||
        pageScope(t.url) === 'outside'
      )
        fail('Gemini target changed.');
      this.#url = t.url;
      return pageScope(t.url);
    };
    const send = (method, params = {}, ms = 6500) =>
      new Promise((resolve, reject) => {
        const id = ++seq;
        const end = (value, err) => {
          clearTimeout(timer);
          pending.delete(id);
          if (err) reject(err);
          else resolve(value);
        };
        const timer = setTimeout(() => end(null, Error('Chrome response timeout.')), ms);
        pending.set(id, (msg) =>
          end(msg.result, msg.error ? Error('Chrome command unavailable.') : null)
        );
        session
          .send('Target.sendMessageToTarget', {
            sessionId: sid,
            message: JSON.stringify({ id, method, params }),
          })
          .catch((e) => end(null, e));
      });
    const read = async (fn, args = {}) => {
      const kind = await check();
      const expression =
        '(()=>{if((' +
        pageScope.toString() +
        ')(location.href)!==' +
        JSON.stringify(kind) +
        ')return null;return (' +
        fn.toString() +
        ')(' +
        JSON.stringify(args) +
        ')})()';
      const answer = await send('Runtime.evaluate', { expression, returnByValue: true });
      if (answer.exceptionDetails || answer.result?.value == null)
        fail('Gemini changed during the page check.');
      return answer.result.value;
    };
    try {
      await check();
      sid = (await session.send('Target.attachToTarget', { targetId: this.#id, flatten: false }))
        .sessionId;
      session.on('Target.receivedMessageFromTarget', receive);
      return await work({ read, send, check, on: (name, cb) => listeners.set(name, cb) });
    } finally {
      session.off('Target.receivedMessageFromTarget', receive);
      if (sid) await session.send('Target.detachFromTarget', { sessionId: sid }).catch(() => {});
      await session.detach().catch(() => {});
    }
  }
}

// Read only the account widget and the presence of the composer. Return no
// draft, contact list, conversation text, cookies or request contents.
function accountSnapshot({ widgets, onlyHome, accountOnly = false }) {
  if (onlyHome && !/^\/(?:u\/\d+\/)?app\/?$/.test(location.pathname)) return { unavailable: true };
  const shown = (el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible';
  const all = (sel) => [...document.querySelectorAll(sel)].filter(shown);
  const label = (el) => el.getAttribute('aria-label') || el.getAttribute('title') || '';
  const controls = all('a,button,[role="button"],[role="link"]');
  const ac = controls.filter(
    (el) =>
      /^Google\s*(?:\u5e10\u53f7|\u8d26\u53f7|\u8d26\u6237|\u5e33\u6236|\u5e33\u865f|Account)(?=$|[\s:\uff1a])/i.test(label(el)) ||
      el.matches(widgets)
  );
  const account = {
    count: ac.length,
    control:
      ac.length === 1
        ? {
            label: label(ac[0]),
            text: ac[0].innerText || '',
            accountWidget: ac[0].matches(widgets),
          }
        : null,
    visible: document.visibilityState === 'visible',
  };
  if (accountOnly) return account;
  const edit = all('[contenteditable=true],textarea');
  const history = all(
    'user-query,model-response,[data-message-author-role],[data-testid="user-query"],[data-test-id="user-query"],[data-testid="model-response"],[data-test-id="model-response"]'
  ).length;
  return {
    ...account,
    history,
    signIn: controls.some((el) =>
      /^(?:\u767b\u5f55|\u767b\u5165|Sign in|Log in)$/i.test((label(el) || el.innerText || '').trim())
    ),
    tools: controls.some((el) => /(?:\u4e0a\u4f20.*\u5de5\u5177|\u5de5\u5177.*\u4e0a\u4f20|Uploads?.*tools|Tools)/i.test(label(el))),
    composer: edit.length === 1 && !edit[0].disabled && !edit[0].readOnly,
    empty: edit.length === 1 && !(edit[0].value ?? edit[0].innerText ?? '').trim(),
  };
}

module.exports = { browserHomes, accountSnapshot, pageScope, homeURL };
