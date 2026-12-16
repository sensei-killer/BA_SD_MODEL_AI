'use strict';
// Match an account inside a dedicated account control, never in chat titles,
// greetings or drafts. Only counts and booleans go to the operator.
const { createHmac, randomBytes } = require('node:crypto');
const key = randomBytes(32);
const accountPrefix = /^Google\s*(?:\u5e10\u53f7|\u8d26\u53f7|\u8d26\u6237|\u5e33\u6236|\u5e33\u865f|Account)(?=$|[\s:\uff1a])[\s:\uff1a]*/i;
const normalize = (text) =>
  String(text || '')
    .normalize('NFC')
    .replace(/[\u200e\u200f\u2066-\u2069]/g, '')
    .replace(/\s+/g, ' ')
    .trim();

const { pageScope: scope, browserHomes, accountSnapshot } = require('./gemini-target');

function matchControl(control, name) {
  const expected = normalize(name);
  if (!expected || !control) return false;
  const label = normalize(control.label);
  const google = accountPrefix.test(label);
  if (!google && !control.accountWidget) return false;
  // A named Google account label takes precedence over any child text.
  const identity = google ? label.replace(accountPrefix, '') : '';
  if (identity) {
    const plain = identity
      .replace(/\s*\([^()\s@]+@[^()\s@]+\)$/, '')
      .replace(/\s+[^()\s@]+@[^()\s@]+$/, '')
      .trim();
    return plain === expected;
  }
  // Newer sidebar widgets render the plan on a separate line.
  const parts = String(control.text || '')
    .split(/\r?\n/)
    .map(normalize)
    .filter(Boolean);
  if (parts.length > 1 && /^(?:Pro|Ultra|Plus|Google AI (?:Pro|Ultra|Plus))$/i.test(parts.at(-1)))
    parts.pop();
  return parts.length === 1 && parts[0] === expected;
}

const widgetSelector = [
  'button[data-test-id="account-menu-button"]',
  'button[data-test-id="account-button"]',
  'button[data-testid="account-menu-button"]',
  'account-switcher button[aria-haspopup]',
  'account-menu button[aria-haspopup]',
  'a[href^="https://accounts.google.com/SignOutOptions"]',
].join(',');

function checkIdentity(control, name, count) {
  const matched = count === 1 && matchControl(control, name);
  const token = matched
    ? createHmac('sha256', key)
        .update(JSON.stringify([normalize(control.label), normalize(control.text)]))
        .digest('hex')
    : null;
  return { count, matched, token };
}

async function identity(page, name) {
  const state = await page.use((api) =>
    api.read(accountSnapshot, { widgets: widgetSelector, accountOnly: true })
  );
  return checkIdentity(state.control, name, state.count);
}

async function inspect(page, name) {
  if (page.isClosed() || scope(page.url()) !== 'new') return {};
  const snap = await page.use((api) =>
    api.read(accountSnapshot, { widgets: widgetSelector, onlyHome: true })
  );
  if (snap.unavailable || page.isClosed() || scope(page.url()) !== 'new') return {};
  const id = checkIdentity(snap.control, name, snap.count);
  const { visible, signIn, history, tools, composer, empty } = snap;
  return {
    view: {
      kind: 'new',
      visible,
      signIn,
      history,
      tools,
      composer,
      empty,
      accountControls: id.count,
      expectedName: id.matched,
    },
    token: id.token,
  };
}

function eligible(view) {
  return !!(
    view &&
    view.kind === 'new' &&
    view.accountControls === 1 &&
    view.expectedName &&
    !view.signIn &&
    view.history === 0 &&
    view.composer &&
    view.empty
  );
}

async function scan(browser, name, listHomes = browserHomes) {
  const summary = {
    stage: 'scan',
    homeContexts: 0,
    emptyPageURLs: 0,
    visible: 0,
    withTools: 0,
    accountMissing: 0,
    accountAmbiguous: 0,
    accountMismatch: 0,
    accountMatched: 0,
    signIn: 0,
    history: 0,
    missingEditor: 0,
    hasDraft: 0,
    unavailable: 0,
    ready: 0,
  };
  const targets = [];
  const { pages, contexts } = await listHomes(browser);
  summary.homeContexts = contexts;
  for (const page of pages) {
    if (scope(page.url()) !== 'new' || page.isClosed()) continue;
    summary.emptyPageURLs++;
    const { view, token } = await inspect(page, name).catch(() => ({}));
    if (!view) {
      summary.unavailable++;
      continue;
    }
    if (view.visible) summary.visible++;
    if (view.tools) summary.withTools++;
    if (view.signIn) summary.signIn++;
    if (view.history) summary.history++;
    if (!view.accountControls) summary.accountMissing++;
    else if (view.accountControls > 1) summary.accountAmbiguous++;
    else if (!view.expectedName) summary.accountMismatch++;
    else {
      summary.accountMatched++;
      if (!view.signIn && !view.history) {
        if (!view.composer) summary.missingEditor++;
        else if (!view.empty) summary.hasDraft++;
      }
    }
    if (eligible(view) && token) targets.push({ page, token });
  }
  summary.ready = targets.length;
  summary.decision = !summary.emptyPageURLs
    ? 'no_gemini_home'
    : summary.unavailable
      ? 'incomplete_scan'
      : targets.length > 1
        ? 'ambiguous'
        : targets.length === 1
          ? 'unique'
          : !summary.accountMatched
            ? 'no_verified_account'
            : 'no_blank_editor';
  return { summary, target: summary.decision === 'unique' ? targets[0] : null };
}

// An explicit new-chat command may inspect account controls on existing
// Gemini conversations. Never read their messages, prompts or draft text.
async function newChat(browser, name, list = browserHomes) {
  const homes = await scan(browser, name, list);
  if (
    homes.target ||
    !['no_gemini_home', 'no_verified_account', 'no_blank_editor'].includes(homes.summary.decision)
  )
    return homes;
  const { pages } = await list(browser, 'conversation');
  const sources = [];
  for (const page of pages) {
    if (scope(page.url()) !== 'conversation' || page.isClosed()) continue;
    const id = await identity(page, name).catch(() => null);
    if (!id || !id.count || id.count > 1 || scope(page.url()) !== 'conversation')
      return { summary: { stage: 'new_chat', decision: 'incomplete_scan' } };
    if (id.token) sources.push({ page, token: id.token });
  }
  const tokens = new Set(sources.map((src) => src.token));
  if (tokens.size !== 1)
    return {
      summary: { stage: 'new_chat', decision: sources.length ? 'ambiguous' : 'no_verified_account' },
    };
  const source = sources[0];
  // Two conversations are interchangeable only if both the browser context
  // and the account route agree. Never use foreground focus to pick a user.
  if (!sources.every((src) => source.page.sameAccountRoute(src.page)))
    return { summary: { stage: 'new_chat', decision: 'ambiguous' } };
  if ((await identity(source.page, name)).token !== source.token) throw Error('Account changed.');
  const matches = await source.page.openHome();
  return {
    summary: { stage: 'new_chat', decision: 'opening' },
    pending: { token: source.token, matches },
  };
}

module.exports = { scope, identity, matchControl, scan, checkIdentity, widgetSelector, newChat };
