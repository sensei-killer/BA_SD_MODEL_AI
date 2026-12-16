#!/usr/bin/env node
'use strict';
// Interactive Gemini adapter for the SD character workflow. Chrome grants access through its
// own connection dialog. No browser launch, profile copies or request logs.
const { chromium } = require('playwright-core');
const readline = require('node:readline');
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const fs = require('node:fs');
const crypto = require('node:crypto');
const arg = (name) =>
  process.argv
    .slice(2)
    .find((a) => a.startsWith('--' + name + '='))
    ?.slice(name.length + 3);
const output = (x) => console.log(JSON.stringify(x));
const textError = (message) => Object.assign(new Error(message), { publicMessage: message });
const { scope, scan, identity, newChat } = require('./gemini-session');
function loadJob(manifest, step) {
  if (!manifest || !path.isAbsolute(manifest) || !/^[a-z0-9_-]+$/.test(step))
    throw textError('Provide an absolute manifest path and a step ID.');
  const python = path.resolve(__dirname, '../gemini_web.py');
  const res = spawnSync('python', ['-B', python, manifest, '--draft', step], {
    encoding: 'utf8',
    windowsHide: true,
  });
  if (res.status !== 0)
    throw textError('No draft. Check the local manifest, pending downloads, and prior sheets.');
  const { draft, ratio } = JSON.parse(res.stdout);
  const root = path.dirname(fs.realpathSync(manifest));
  if (ratio !== '16:9' || !draft?.prompt || !draft.attachments?.length)
    throw textError('Unexpected job type.');
  const files = draft.attachments.map((ref) => {
    const file = fs.realpathSync(path.resolve(root, ref.file));
    const rel = path.relative(root, file);
    if (
      path.isAbsolute(rel) ||
      rel.startsWith('..') ||
      !/^(refs|sheets)[\\/][\w.-]+\.(?:png|jpe?g|webp)$/i.test(rel)
    )
      throw textError('Unexpected input path.');
    if (crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex') !== ref.sha256)
      throw textError('A reference changed. Refresh the job.');
    return file;
  });
  return { root, manifest, step, files, ratio, draft };
}
async function start() {
  const diagnostic = process.argv.includes('--diagnose');
  const interactive = process.argv.includes('--reconnect');
  if (diagnostic === interactive)
    throw textError('Choose --diagnose for read-only mode or --reconnect for an interactive session.');
  const name = (arg('account') || process.env.GEMINI_EXPECTED_NAME || '').trim();
  if (!name) throw textError('Specify the Google display name shown in Gemini.');
  const step = arg('step');
  if (interactive && !step) throw textError('Select one explicit step with --step.');
  // Diagnostic mode never opens the job manifest or its attachments.
  const job = diagnostic ? null : loadJob(arg('manifest'), step);
  output({ mode: diagnostic ? 'read_only' : 'interactive', action: 'request_chrome_consent' });
  let browser;
  try {
    browser = await chromium.connectOverCDP('chrome', {
      noDefaults: true,
      isLocal: true,
      timeout: 150000,
    });
  } catch (e) {
    const diagnostics = [
      ...new Set(
        e.message.match(
          /ENOENT|ECONNREFUSED|ECONNRESET|EACCES|timeout|handshake|declined|denied|\b(?:400|401|403|404|500|503)\b|connection closed|browser has been closed|WebSocket error|remote debugging enabled/gi
        ) || []
      ),
    ];
    output({ stage: 'connection', name: e.name, diagnostics });
    throw textError('Chrome did not establish a connection.');
  }
  try {
    output({ stage: 'connected' });
    const session = { job, name, loadJob };
    const rl = readline.createInterface({ input: process.stdin, terminal: false });
    browser.on('disconnected', () => rl.close());
    const idle = () => setTimeout(() => rl.close(), 12 * 60 * 1000);
    let timer = idle();
    try {
      output(await command('scan', browser, session));
      for await (const input of rl) {
        clearTimeout(timer);
        const cmd = input.trim();
        if (cmd === 'quit') break;
        try {
          if (cmd) output(await command(cmd, browser, session));
        } catch (e) {
          output({ error: e.publicMessage || e.name });
        }
        timer = idle();
      }
    } finally {
      clearTimeout(timer);
      rl.close();
    }
  } finally {
    // For an attached browser this only disconnects the local client.
    await browser.close().catch(() => {});
  }
}

// One explicit command per approved step. Never retry an upload or a send.
async function generateOne(s, perform, options = {}) {
  if (!s.job || !s.page || !s.pinned) throw textError('No selected job and account.');
  if (s.started || s.filesChosen || s.prepared || s.submitted || s.downloaded)
    throw textError('The session already has a request. Inspect its status before continuing.');
  s.started = true;
  const report = options.report || (() => {});
  const mode = await perform('image', s);
  if (mode.action !== 'selected_image_mode') return mode;
  const draft = await perform('prepare', s);
  if (draft.action !== 'prepared') return draft;
  report({ stage: 'prepared', files: draft.files, ratio: s.job.ratio });
  const sent = await perform('submit', s);
  if (sent.action !== 'sent') return sent;
  report(sent);
  return waitForResult(s, perform, options);
}

// During generation the app may temporarily leave its conversation route.
// Only repeat status checks. Never change the pinned route or retry a click.
async function waitForResult(s, perform, options = {}) {
  if (!s.submitted || s.downloaded || s.downloading) throw textError('No pending request to check.');
  const wait = options.wait || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  const report = options.report || (() => {});
  const deadline = Date.now() + 6 * 60 * 1000;
  let lastReport = Date.now();
  let changes = 0;
  async function poll() {
    try {
      const current = await perform('result', s);
      changes = 0;
      return current;
    } catch (e) {
      if (e.code !== 'ROUTE_CHANGED' || ++changes >= 3) throw e;
      report({ stage: 'waiting_for_pinned_conversation' });
      return null;
    }
  }
  while (Date.now() < deadline) {
    await wait(3000);
    const state = await poll();
    if (!state) continue;
    if (Date.now() - lastReport > 30000) {
      report({ stage: 'checking_result', busy: state.busy, images: state.images?.length || 0 });
      lastReport = Date.now();
    }
    if (
      state.error ||
      state.limit ||
      state.queries > 1 ||
      state.responses > 1 ||
      state.images?.length > 1
    )
      return { action: 'inspect_response', ...state };
    if (!state.ready) continue;
    await wait(1200);
    const stable = await poll();
    if (!stable?.ready || JSON.stringify(stable.images) !== JSON.stringify(state.images)) continue;
    return perform('download', s);
  }
  return { action: 'inspect_existing_request', submitted: true };
}

async function command(cmd, browser, s, listHomes) {
  if (cmd === 'new-chat' && !s.job) throw textError('Read-only mode. No new chat can be opened.');
  if (cmd === 'new-chat' && s.page) throw textError('A page is already pinned.');
  if (cmd === 'scan' || cmd === 'new-chat' || (cmd === 'status' && !s.page)) {
    const result =
      cmd === 'new-chat' && !s.pending
        ? await newChat(browser, s.name, listHomes)
        : await scan(browser, s.name, listHomes);
    if (result.pending) s.pending = result.pending;
    const { summary, target } = result;
    if (target && s.pending && (!s.pending.matches(target.page) || target.token !== s.pending.token))
      return { stage: 'scan', decision: 'new_chat_mismatch', locked: false };
    if (!s.page && s.job && target) {
      delete s.pending;
      s.page = target.page;
      s.pinned = target.token;
      s.accountPath = new URL(s.page.url()).pathname;
    }
    return { ...summary, locked: !!s.page };
  }
  if (!s.job) throw textError('Read-only mode. Only scan, status and quit are available.');
  if (!s.page) throw textError('No verified blank conversation. Run scan after resolving the mismatch.');
  if (s.page.isClosed()) throw textError('The selected page closed. No other page was selected.');
  if (cmd === 'status') {
    const id = await identity(s.page, s.name);
    const kind = scope(s.page.url());
    return {
      kind,
      accountVerified: !!id.token && id.token === s.pinned,
      imageSelected: !!s.imageSelected,
      filesChosen: !!s.filesChosen,
      prepared: !!s.prepared,
      submitted: !!s.submitted,
    };
  }
  if (cmd === 'wait-result')
    return waitForResult(s, require('./gemini-actions').run, { report: output });
  if (cmd === 'generate-one') return generateOne(s, require('./gemini-actions').run, { report: output });
  if (!['controls', 'image', 'prepare', 'submit', 'result', 'download'].includes(cmd))
    throw textError('Unknown command.');
  return require('./gemini-actions').run(cmd, s);
}

module.exports = { scope, loadJob, textError, command, generateOne, waitForResult };
if (require.main === module)
  start().catch((e) => {
    output({ error: e.publicMessage || e.name });
    process.exitCode = 1;
  });
