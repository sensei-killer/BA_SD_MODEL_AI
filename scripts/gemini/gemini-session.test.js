'use strict';
// No browser, network, project assets or account information required.
const test = require('node:test');
const assert = require('node:assert/strict');
const { matchControl, scan, scope } = require('./gemini-session');
const listHomes = async (b) => ({ pages: b.pages, contexts: 1 });
const command = (cmd, b, s) => require('./gemini-web').command(cmd, b, s, listHomes);
const expected = 'Example User';
const url = 'https://gemini.google.com/app?hl=zh';
function fakePage(opts = {}) {
  const state = { url, label: 'Google Account: Example User (example@example.invalid)', ...opts };
  return {
    state,
    isClosed: () => !!state.closed,
    url: () => state.url,
    use: async (work) =>
      work({
        read: async (fn) => {
          if (state.unavailable) throw new Error('No access');
          if (fn.name !== 'accountSnapshot') throw new Error('Unexpected page read');
          if (state.navigate) state.url = 'https://example.invalid/';
          return {
            count: state.controls ?? (state.widget || state.label?.startsWith('Google') ? 1 : 0),
            control: { label: state.label, text: state.text || '', accountWidget: !!state.widget },
            visible: !state.hidden,
            signIn: !!state.login,
            history: state.history || 0,
            tools: true,
            composer: !state.readOnly && !state.noEditor,
            empty: !state.draft,
          };
        },
      }),
  };
}
const browserOf = (...pages) => ({ pages });
const check = (...pages) => scan(browserOf(...pages), expected, listHomes);
const session = () => ({
  name: expected,
  job: { root: '.', step: 'test', draft: { fingerprint: 'fixture' } },
});

test('only the Gemini app home is considered a new chat', () => {
  assert.equal(scope(url), 'new');
  assert.equal(scope('https://gemini.google.com/u/2/app/'), 'new');
  assert.equal(scope('https://gemini.google.com/app/0123abc'), 'conversation');
  for (const bad of [
    '',
    'chrome://inspect/',
    'about:blank',
    'https://gemini.google.com.invalid/app',
    'http://gemini.google.com/app',
    'https://gemini.google.com/share/test',
  ])
    assert.equal(scope(bad), 'outside');
});
test('exact account name, including localized spacing and optional address', () => {
  for (const label of [
    'Google Account: Example User',
    'Google \u8d26\u53f7\uff1a Example\u00a0User\n(n@example.invalid)',
    'Google \u5e33\u6236\uff1aExample User',
  ]) {
    assert.equal(matchControl({ label }, expected), true);
  }
  for (const label of [
    'Google Account: Example User2',
    'Google Account: Another Example User',
    'Google \u8d26\u53f7\uff1aExample User B',
    '',
  ]) {
    assert.equal(matchControl({ label, text: expected }, expected), false);
  }
});
test('sidebar text is accepted only inside an account widget', async () => {
  const target = fakePage({ widget: true, label: '', text: expected + '\nPro' });
  assert.equal((await check(target)).target.page, target);
  assert.equal(matchControl({ text: expected + '\nPro' }, expected), false);
  assert.equal(matchControl({ text: expected + ' Pro', accountWidget: true }, expected), false);
});
test('a different account, misleading body text and missing controls cannot qualify', async () => {
  const other = fakePage({ label: 'Google Account: Other', text: expected });
  const missing = fakePage({ label: '', text: expected });
  const { summary, target } = await check(other, missing);
  assert.equal(target, null);
  assert.equal(summary.accountMismatch, 1);
  assert.equal(summary.accountMissing, 1);
});
test('only a unique matching blank page qualifies, even in the background', async () => {
  const background = fakePage({ hidden: true });
  const wrong = fakePage({ label: 'Google Account: Other User' });
  const { target, summary } = await check(wrong, background);
  assert.equal(target.page, background);
  assert.equal(summary.visible, 1);
  assert.equal(summary.ready, 1);
  assert.equal(JSON.stringify(summary).includes(expected), false);
  assert.equal(JSON.stringify(summary).includes('@'), false);
  assert.equal(JSON.stringify(summary).includes(target.token), false);
});
test('two identical account pages do not get resolved by foreground status', async () => {
  const { target, summary } = await check(fakePage({ hidden: true }), fakePage());
  assert.equal(target, null);
  assert.equal(summary.decision, 'ambiguous');
});
test('a missing page is distinguishable from an account mismatch', async () => {
  const { target, summary } = await check(
    fakePage({ url: 'https://example.invalid/', unavailable: true }),
    fakePage({ url: 'https://gemini.google.com/app/xyz', unavailable: true })
  );
  assert.equal(target, null);
  assert.equal(summary.decision, 'no_gemini_home');
});
test('drafts, history, login pages, stale controls and missing editors fail closed', async () => {
  for (const options of [
    { draft: 'existing draft' },
    { history: 2 },
    { login: true },
    { noEditor: true },
    { readOnly: true },
    { controls: 2 },
    { navigate: true },
    { unavailable: true },
  ]) {
    assert.equal((await check(fakePage(options))).target, null);
  }
});
test('an incomplete scan cannot lock a different page', async () => {
  const { target, summary } = await check(fakePage(), fakePage({ unavailable: true }));
  assert.equal(summary.decision, 'incomplete_scan');
  assert.equal(target, null);
});
test('diagnostic mode cannot pin, click, upload or send, even with a unique account', async () => {
  const b = browserOf(fakePage());
  const s = { name: expected };
  const report = await command('scan', b, s);
  assert.equal(report.decision, 'unique');
  assert.equal(report.locked, false);
  for (const cmd of ['image', 'controls', 'prepare', 'submit', 'result', 'download', 'generate-one']) {
    await assert.rejects(command(cmd, b, s), /Read-only/);
  }
  assert.equal(s.page, undefined);
});
test('a second scan can find the desired page without reconnecting', async () => {
  const s = session(),
    pages = [fakePage({ label: 'Google Account: Other' })];
  const b = { pages };
  assert.equal((await command('scan', b, s)).locked, false);
  await assert.rejects(command('prepare', b, s), /No verified/);
  pages.push(fakePage());
  assert.equal((await command('scan', b, s)).locked, true);
  assert.equal(s.page, pages[1]);
});
test('no automatic switch after pinning, even when another blank page appears', async () => {
  const s = session(),
    initial = fakePage(),
    other = fakePage();
  const b = browserOf(initial);
  await command('scan', b, s);
  initial.state.label = 'Google Account: Other';
  await command('scan', browserOf(initial, other), s);
  assert.equal(s.page, initial);
  assert.equal((await command('status', b, s)).accountVerified, false);
  for (const action of ['controls', 'image', 'prepare', 'submit']) {
    await assert.rejects(command(action, b, s), /account could not be verified/);
  }
  initial.state.closed = true;
  await assert.rejects(command('status', b, s), /page closed/);
});
test('different accounts sharing a display name cannot replace the pinned account', async () => {
  const s = session(),
    page = fakePage(),
    b = browserOf(page);
  await command('scan', b, s);
  page.state.label = 'Google Account: Example User (other@example.invalid)';
  assert.equal((await command('status', b, s)).accountVerified, false);
  await assert.rejects(command('image', b, s), /account could not be verified/);
});
test('changing the conversation path invalidates the previous page selection', async () => {
  const s = session(),
    page = fakePage(),
    b = browserOf(page);
  await command('scan', b, s);
  page.state.url = 'https://gemini.google.com/u/1/app';
  await assert.rejects(command('image', b, s), /No verified fresh/);
});

const listByKind = async (b, kind = 'new') => ({
  pages: b.pages.filter((p) => scope(p.url()) === kind),
  contexts: 1,
});
function newChatFixture(options = {}) {
  const old = fakePage({ url: 'https://gemini.google.com/u/2/app/abc?hl=en', history: 3, ...options });
  const fresh = fakePage({ url: 'https://gemini.google.com/u/2/app?hl=en' });
  const browser = browserOf(old);
  let opened = 0;
  old.sameAccountRoute = (page) => page === old;
  old.openHome = async () => {
    opened++;
    return (page) => page === fresh;
  };
  const state = session();
  return {
    old,
    fresh,
    browser,
    state,
    opened: () => opened,
    run: (cmd) => require('./gemini-web').command(cmd, browser, state, listByKind),
  };
}

test('a new home keeps only the account route and UI language', () => {
  const { homeURL } = require('./gemini-target');
  assert.equal(
    homeURL('https://gemini.google.com/u/2/app/abcdef?hl=en&tracking=123#notes'),
    'https://gemini.google.com/u/2/app?hl=en'
  );
  assert.equal(homeURL('https://gemini.google.com/app/abcdef/'), 'https://gemini.google.com/app');
  assert.throws(() => homeURL('https://example.invalid/app/abcdef'));
});

test('a new chat pins only the new target with an unchanged account signal', async () => {
  const f = newChatFixture();
  assert.equal((await f.run('scan')).locked, false);
  assert.equal(f.opened(), 0);
  assert.equal((await f.run('new-chat')).decision, 'opening');
  await f.run('new-chat');
  assert.equal(f.opened(), 1);
  const other = fakePage();
  f.browser.pages.push(other);
  assert.equal((await f.run('scan')).decision, 'new_chat_mismatch');
  f.browser.pages.pop();
  f.browser.pages.push(f.fresh);
  f.fresh.state.label = 'Google Account: Example User (changed@example.invalid)';
  assert.equal((await f.run('scan')).locked, false);
  f.fresh.state.label = f.old.state.label;
  assert.equal((await f.run('scan')).locked, true);
  assert.equal(f.state.page, f.fresh);
  await assert.rejects(f.run('new-chat'), /already pinned/);
});

test('new-chat reuses a verified blank page and never creates one on a guessed account', async () => {
  const f = newChatFixture();
  f.browser.pages.push(f.fresh);
  assert.equal((await f.run('new-chat')).locked, true);
  assert.equal(f.opened(), 0);
  const g = newChatFixture({ label: 'Google Account: Someone Else' });
  assert.equal((await g.run('new-chat')).decision, 'no_verified_account');
  assert.equal(g.opened(), 0);
  const h = newChatFixture();
  h.browser.pages.push(fakePage({ url: h.old.url() }));
  assert.equal((await h.run('new-chat')).decision, 'ambiguous');
  assert.equal(h.opened(), 0);
  await assert.rejects(command('new-chat', h.browser, { name: expected }), /Read-only/);
});
