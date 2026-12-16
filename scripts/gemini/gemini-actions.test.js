'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const vm = require('node:vm');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { checkIdentity, scan } = require('./gemini-session');
const { run, acceptsFiles, turnInfo, attachmentView } = require('./gemini-target-actions');
const { receipt, record } = require('./gemini-actions');
const { browserHomes } = require('./gemini-target');
const home = 'https://gemini.google.com/app?hl=zh';
const name = 'Example User';
const control = { label: 'Google Account: ' + name, text: name + '\nPro', accountWidget: true };
const snapshot = {
  count: 1,
  control,
  visible: true,
  signIn: false,
  history: 0,
  tools: true,
  composer: true,
  empty: true,
};
const fakeElement = (label, extra = {}) => ({
  getAttribute: (k) => (k === 'aria-label' ? label : null),
  getClientRects: () => [{}],
  innerText: label,
  matches: () => false,
  ...extra,
});
function sampleDOM(select) {
  return {
    document: { querySelectorAll: select, visibilityState: 'visible' },
    location: new URL(home),
    URL,
    getComputedStyle: () => ({ visibility: 'visible' }),
  };
}

test('the approved browser can list two contexts even when the first page is wrong', async () => {
  const infos = [
    { url: home, type: 'page', targetId: 'a', browserContextId: 'first' },
    { url: home, type: 'page', targetId: 'b', browserContextId: 'second' },
    { url: home.replace('app?', 'app/old?'), type: 'page', targetId: 'c', browserContextId: 'first' },
    { url: 'https://other.invalid/', type: 'page', targetId: 'd', browserContextId: 'first' },
  ];
  const attached = [],
    detached = [];
  const b = {
    isConnected: () => true,
    newBrowserCDPSession: async () => {
      const session = new EventEmitter();
      session.detach = async () => {};
      session.send = async (method, p) => {
        switch (method) {
          case 'Target.getTargets':
            return { targetInfos: infos };
          case 'Target.getTargetInfo':
            return { targetInfo: infos.find((i) => i.targetId === p.targetId) };
          case 'Target.attachToTarget':
            attached.push(p.targetId);
            return { sessionId: p.targetId };
          case 'Target.detachFromTarget':
            detached.push(p.sessionId);
            return {};
          case 'Target.sendMessageToTarget': {
            const { method, params, id } = JSON.parse(p.message);
            assert.equal(method, 'Runtime.evaluate');
            const account = p.sessionId === 'b' ? control.label : 'Google Account: Another';
            const dom = sampleDOM((sel) =>
              sel.startsWith('a,button')
                ? [fakeElement(account)]
                : sel.startsWith('[contenteditable')
                  ? [fakeElement('')]
                  : []
            );
            const value = vm.runInNewContext(params.expression, dom);
            session.emit('Target.receivedMessageFromTarget', {
              sessionId: p.sessionId,
              message: JSON.stringify({ id, result: { result: { value } } }),
            });
            return {};
          }
          default:
            throw Error('Unexpected method ' + method);
        }
      };
      return session;
    },
  };
  const { summary, target } = await scan(b, name);
  assert.equal(summary.homeContexts, 2);
  assert.equal(summary.accountMismatch, 1);
  assert.equal(summary.decision, 'unique');
  assert.deepEqual(attached, ['a', 'b']);
  assert.deepEqual(detached, attached);
  assert.ok(target.token);
  assert.equal(JSON.stringify(summary).includes(name), false);
  const { pages } = await browserHomes(b);
  infos[1].browserContextId = 'changed';
  await assert.rejects(
    pages[1].use(() => {}),
    /target changed/
  );
});
test('JPEG display names must match both PNG stems exactly', () => {
  const names = ['design.png', 'pose.png'];
  const namesOnScreen = ['design.jpg', 'pose.jpg'];
  const dom = sampleDOM((sel) =>
    sel.startsWith('button') ? namesOnScreen.map((file) => fakeElement('\u79fb\u9664\u201c' + file + '\u201d')) : []
  );
  const read = () =>
    vm.runInNewContext('(' + attachmentView.toString() + ')({names})', { ...dom, names });
  assert.deepEqual(Array.from(read().named), [true, true]);
  namesOnScreen[1] = 'wrong-pose.jpg';
  assert.deepEqual(Array.from(read().named), [true, false]);
});
test('acceptance is checked for every local image format', () => {
  assert.equal(acceptsFiles('image/png,image/jpeg', ['a.png', 'b.jpg']), true);
  assert.equal(acceptsFiles('image/*', ['a.webp', 'b.jpeg']), true);
  assert.equal(acceptsFiles('image/png', ['a.png', 'b.jpg']), false);
  assert.equal(acceptsFiles('application/pdf', ['a.png']), false);
});
test('only the image in the matching model response counts', () => {
  const image = fakeElement('', { complete: true, naturalWidth: 2720, naturalHeight: 1530 });
  const response = fakeElement('', { querySelectorAll: (sel) => (sel === 'img' ? [image] : []) });
  const prompt = fakeElement('Fixture user message');
  const dom = sampleDOM((sel) =>
    sel.includes('[data-testid="user-query"]')
      ? [prompt]
      : sel.includes('[data-testid="model-response"]')
        ? [response]
        : sel === 'img'
          ? [image, image]
          : []
  );
  const read = (begin) =>
    vm.runInNewContext('(' + turnInfo.toString() + ')({begin})', { ...dom, begin });
  assert.equal(read('Fixture').images.length, 1);
  assert.equal(read('Other message').promptMatches, false);
});
function draft(opts = {}) {
  const clicks = [],
    records = [];
  const ui = {
    send: async (method, p) => {
      assert.equal(method, 'Input.dispatchMouseEvent');
      clicks.push(p.type);
    },
    read: async (fn, params = {}) => {
      if (fn.name === 'accountSnapshot') return snapshot;
      if (fn.name === 'widgets')
        return params.select
          ? { matches: 1, x: 100, y: 100 }
          : {
              controls: ['\u53d6\u6d88\u9009\u62e9\u201c\u521b\u4f5c\u56fe\u7247\u201d', opts.ratio || '\u5bbd\u9ad8\u6bd4\uff0c16:9', '\u53d1\u9001\u6d88\u606f'].map((name) => ({
                name,
                hit: true,
              })),
            };
      if (fn.name === 'attachmentView')
        return { busy: !!opts.busy, removals: 2, local: opts.thumbs ?? 2, named: [true, !opts.missing] };
      if (fn.name === 'promptStatus') return { equal: !opts.changed };
      throw Error('Unexpected query');
    },
  };
  const state = {
    name,
    pinned: checkIdentity(control, name, 1).token,
    accountPath: '/app',
    prepared: true,
    job: { step: 'first', draft: { prompt: 'Example' }, files: ['design.png', 'pose.png'] },
    imageSelected: true,
    filesChosen: true,
    before: { local: 0 },
    page: { url: () => home, use: (work) => work(ui) },
  };
  const ops = {
    verifyFiles: () => {},
    receipt: () => path.join(__dirname, 'fixture.invalid'),
    record: (job, stage) => records.push(stage),
  };
  return { submit: () => run('submit', state, ops), clicks, records };
}
test('a partial upload, wrong ratio or modified prompt must not send', async () => {
  for (const opts of [
    { busy: true },
    { thumbs: 1 },
    { missing: true },
    { ratio: '\u5bbd\u9ad8\u6bd4\uff0c1:1' },
    { changed: true },
  ]) {
    const d = draft(opts);
    await assert.rejects(d.submit());
    assert.deepEqual(d.clicks, []);
    assert.deepEqual(d.records, []);
  }
});
test('a verified request receives one click and cannot be submitted twice', async () => {
  const d = draft();
  assert.equal((await d.submit()).requests, 1);
  await assert.rejects(d.submit());
  assert.deepEqual(d.clicks, ['mouseMoved', 'mousePressed', 'mouseReleased']);
  assert.deepEqual(d.records, ['submitting', 'sent']);
});
test('an existing receipt blocks a second request even after restart', (t) => {
  const dir = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'gemini-receipt-')));
  const job = { root: dir, step: 'fixture', draft: { fingerprint: '0123456789abcdef'.repeat(4) } };
  t.after(() => {
    if (fs.existsSync(receipt(job))) fs.unlinkSync(receipt(job));
    fs.rmdirSync(path.join(dir, 'checks'));
    fs.rmdirSync(dir);
  });
  record(job, 'submitting');
  assert.throws(() => record(job, 'submitting'), /already recorded/);
  record(job, 'sent');
  assert.throws(() => record(job, 'submitting'), /already recorded/);
  assert.equal(JSON.parse(fs.readFileSync(receipt(job), 'utf8')).stage, 'sent');
});

test('one explicit command prepares once, sends once and checks for a stable result', async () => {
  const { generateOne } = require('./gemini-web');
  const s = { job: { ratio: '16:9' }, pinned: 'fixture', page: {} };
  const actions = [];
  const perform = async (cmd, s) => {
    actions.push(cmd);
    if (cmd === 'image') return { action: 'selected_image_mode' };
    if (cmd === 'prepare') return { action: 'prepared', files: 2 };
    if (cmd === 'submit') {
      s.submitted = true;
      return { action: 'sent' };
    }
    if (cmd === 'result') return { ready: actions.length >= 5, images: [[2720, 1530]] };
    return { action: cmd };
  };
  const outcome = await generateOne(s, perform, { wait: async () => {} });
  assert.equal(outcome.action, 'download');
  assert.deepEqual(actions, ['image', 'prepare', 'submit', 'result', 'result', 'result', 'download']);
  await assert.rejects(generateOne(s, perform), /already has a request/);
  assert.equal(actions.filter((a) => a === 'submit').length, 1);
});
test('the one-step command never submits an unverified upload or retries a limit', async () => {
  const { generateOne } = require('./gemini-web');
  for (const stopAfter of ['prepare', 'result']) {
    const actions = [];
    const perform = async (cmd, s) => {
      actions.push(cmd);
      if (cmd === stopAfter) return cmd === 'prepare' ? { action: 'verify_upload' } : { limit: true };
      if (cmd === 'image') return { action: 'selected_image_mode' };
      if (cmd === 'prepare') return { action: 'prepared', files: 2 };
      if (cmd === 'submit') {
        s.submitted = true;
        return { action: 'sent' };
      }
      throw Error('Unexpected action');
    };
    await generateOne({ job: {}, page: {}, pinned: 'fixture' }, perform, { wait: async () => {} });
    assert.deepEqual(
      actions,
      stopAfter === 'prepare' ? ['image', 'prepare'] : ['image', 'prepare', 'submit', 'result']
    );
  }
});

test('a temporary route change can only retry the status check', async () => {
  const { waitForResult } = require('./gemini-web');
  const s = { submitted: true, conversation: '/app/fixture' };
  const actions = [];
  const perform = async (cmd) => {
    actions.push(cmd);
    if (actions.length === 1) throw Object.assign(Error('Transient route'), { code: 'ROUTE_CHANGED' });
    if (cmd === 'result') return { ready: true, images: [[1920, 1080]] };
    return { action: cmd };
  };
  const response = await waitForResult(s, perform, { wait: async () => {} });
  assert.equal(response.action, 'download');
  assert.deepEqual(actions, ['result', 'result', 'result', 'download']);
  assert.equal(s.conversation, '/app/fixture');
});

test('persistent route mismatches and account errors stop without downloading', async () => {
  const { waitForResult } = require('./gemini-web');
  for (const [code, count] of [
    ['ROUTE_CHANGED', 3],
    ['ACCOUNT_CHANGED', 1],
  ]) {
    const actions = [];
    const perform = async (cmd) => {
      actions.push(cmd);
      throw Object.assign(Error('Mismatch'), { code });
    };
    await assert.rejects(
      waitForResult({ submitted: true }, perform, { wait: async () => {} }),
      /Mismatch/
    );
    assert.deepEqual(actions, Array(count).fill('result'));
  }
  for (const state of [
    {},
    { submitted: true, downloaded: true },
    { submitted: true, downloading: true },
  ]) {
    await assert.rejects(
      waitForResult(state, () => assert.fail('Already finished')),
      /No pending/
    );
  }
});

test('a route mismatch never inspects a different conversation', () => {
  const dom = sampleDOM(() => assert.fail('Unexpected page read'));
  const inspected = vm.runInNewContext(
    '(' + turnInfo.toString() + ')({expectedPath:"/app/fixture"})',
    dom
  );
  assert.equal(inspected.wrongPage, true);
});

test('account checks for new-chat do not read conversation contents', () => {
  const { accountSnapshot } = require('./gemini-target');
  const dom = sampleDOM((sel) => {
    assert.ok(sel.startsWith('a,button'));
    return [fakeElement(control.label)];
  });
  dom.location = new URL('https://gemini.google.com/app/example');
  const inspected = vm.runInNewContext(
    '(' + accountSnapshot.toString() + ')({widgets:"button",accountOnly:true})',
    dom
  );
  assert.equal(inspected.count, 1);
  assert.equal(inspected.history, undefined);
  assert.equal(inspected.empty, undefined);
});

test('the standalone manifest, file lock, and download work in a private job', (t) => {
  const { spawnSync } = require('node:child_process');
  const { loadJob } = require('./gemini-web');
  const { verifyFiles, preserve } = require('./gemini-actions');
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "example's sheet ")));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  for (const dir of ['refs', 'prompts']) fs.mkdirSync(path.join(root, dir));
  const manifest = path.join(root, 'gemini.web.json');
  fs.writeFileSync(
    manifest,
    JSON.stringify({ ratio: '16:9', steps: [{ id: 'flat', inputs: ['refs/design.png'] }] })
  );
  fs.writeFileSync(path.join(root, 'prompts/flat.txt'), 'Create a 16:9 sheet.');
  const create = spawnSync(
    'python',
    [
      '-B',
      '-c',
      [
        'from PIL import Image',
        'Image.new("RGB",(320,180),"red").save("refs/design.png")',
        'Image.new("RGB",(320,180),"green").save("reply.jpeg")',
      ].join('\n'),
    ],
    { cwd: root, windowsHide: true }
  );
  assert.equal(create.status, 0);
  const job = loadJob(manifest, 'flat');
  const session = { job, loadJob };
  assert.equal(job.files.length, 1);
  verifyFiles(session);
  fs.writeFileSync(path.join(root, 'prompts/flat.txt'), 'Different 16:9 prompt.');
  assert.throws(() => verifyFiles(session), /changed/);
  fs.writeFileSync(path.join(root, 'prompts/flat.txt'), 'Create a 16:9 sheet.');
  record(job, 'submitting');
  record(job, 'sent');
  assert.throws(() => preserve(session, job.files[0]), /matches an input/);
  const file = path.join(root, 'reply.jpeg');
  const saved = preserve(session, file);
  assert.equal(saved.file, 'flat.jpg');
  assert.equal(saved.ratioOK, true);
  assert.deepEqual(fs.readFileSync(path.join(root, 'originals', saved.file)), fs.readFileSync(file));
  assert.throws(() => preserve(session, file), { code: 'EEXIST' });
  assert.throws(() => loadJob(manifest, 'flat'), /No draft/);
  const log = JSON.parse(fs.readFileSync(receipt(job), 'utf8'));
  assert.equal(log.stage, 'downloaded');
  assert.ok(!JSON.stringify(log).includes(root));
  assert.ok(!JSON.stringify(log).includes(job.draft.prompt));
});
