'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { accountSnapshot, pageScope } = require('./gemini-target');
const { checkIdentity, widgetSelector } = require('./gemini-session');
const { textError } = require('./gemini-web');
const fail = (msg) => {
  throw textError(msg);
};
function changedRoute() {
  throw Object.assign(textError('The selected conversation changed.'), { code: 'ROUTE_CHANGED' });
}
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function verify(s, ui, fresh = !s.submitted) {
  const snapshot = await ui.read(accountSnapshot, { widgets: widgetSelector, onlyHome: fresh });
  const id = checkIdentity(snapshot.control, s.name, snapshot.count);
  if (!id.matched || !s.pinned || id.token !== s.pinned || snapshot.signIn)
    fail('Gemini account could not be verified.');
  if (!fresh && s.conversation && new URL(s.page.url()).pathname !== s.conversation) changedRoute();
  if (
    fresh &&
    (snapshot.history ||
      pageScope(s.page.url()) !== 'new' ||
      new URL(s.page.url()).pathname !== s.accountPath ||
      !snapshot.composer ||
      s.submitted ||
      fs.existsSync(s.receiptFile))
  )
    fail('No verified fresh conversation.');
  return snapshot;
}

// Only recognize controls in the composer and the tool menus. Exclude the
// conversation list and all account controls from diagnostic output.
function widgets({ select, allowResult = false }) {
  const shown = (el) => !!el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
  const all = (sel) => [...document.querySelectorAll(sel)].filter(shown);
  const norm = (s) =>
    String(s || '')
      .trim()
      .replace(/\s+/g, ' ');
  const editors = all('[contenteditable="true"],textarea');
  const editor = editors.length === 1 ? editors[0] : null;
  const rect = editor?.getBoundingClientRect();
  const menuSelector =
    '[role=menu],[role=listbox],[role=dialog],dialog,.cdk-overlay-pane,mat-menu,mat-bottom-sheet-container';
  const controls = all(
    'button,[role=button],[role=menuitem],[role=menuitemradio],[role=option],[role=menuitemcheckbox],[role=radio]'
  );
  const list = [];
  for (const el of controls) {
    const box = el.getBoundingClientRect();
    if (!box.width || !box.height || el.closest('nav,aside,[role=navigation],conversations-list'))
      continue;
    const name = norm(el.getAttribute('aria-label') || el.innerText || el.title || '');
    const menu = !!el.closest(menuSelector);
    const inResult = !!el.closest(
      'model-response,[data-testid="model-response"],[data-test-id="model-response"]'
    );
    const nearby =
      rect &&
      box.right >= rect.left - 120 &&
      box.left <= rect.right + 180 &&
      box.top <= rect.bottom + 125 &&
      box.bottom >= rect.top - 200;
    const optionName =
      /^(?:\u4e0b\u8f7d|Download|\u4fdd\u5b58|Save|\u5168\u5c3a\u5bf8|\u539f\u56fe|\u5206\u4eab\u56fe\u7247|\u590d\u5236\u56fe\u7247|\u5173\u95ed\u83dc\u5355|Close menu)/i.test(name);
    if (!menu && !nearby && !(allowResult && (inResult || optionName))) continue;
    if (!name || name.length > 86 || /@|\u8d26\u53f7|\u5e10\u53f7|\u8d26\u6237|\u5e33\u865f|Account|\u5bf9\u8bdd\u9009\u9879/i.test(name)) continue;
    if (inResult && !/^(?:\u4e0b\u8f7d|Download|\u4fdd\u5b58|Save|\u66f4\u591a\u9009\u9879$|More options$)/i.test(name)) continue;
    if (/^(?:\u66f4\u591a\u9009\u9879|More options)$/i.test(name) && !inResult) continue;
    if (el.getAttribute('role') === 'radio') continue;
    const entry = {
      name,
      role: el.getAttribute('role') || el.localName,
      disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
      selected:
        el.getAttribute('aria-pressed') === 'true' ||
        el.getAttribute('aria-selected') === 'true' ||
        el.getAttribute('aria-checked') === 'true',
      menu,
    };
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    entry.hit = !!hit && el.contains(hit);

    if (/^(\u5bbd\u9ad8\u6bd4|Aspect ratio)/i.test(name)) entry.ratioText = norm(el.innerText);
    list.push({ el, entry });
  }
  if (!select)
    return {
      controls: list
        .filter((c) => c.entry.hit)
        .slice(0, 30)
        .map((c) => c.entry),
      inputs: all('input[type=file]').length,
      editors: editors.length,
      menuOpen: list.some((c) => c.entry.menu && c.entry.hit),
    };
  const options = list.filter(
    (x) => new RegExp(select, 'i').test(x.entry.name) && !x.entry.disabled && x.entry.hit
  );
  const node = select === '__EDITOR__' ? editor : options.length === 1 ? options[0].el : null;
  if (!node) return { matches: options.length };
  const r = node.getBoundingClientRect();
  const x = r.x + r.width / 2,
    y = r.y + r.height / 2;
  const hit = document.elementFromPoint(x, y);
  if (!hit || !node.contains(hit)) return { matches: 1, blocked: true };
  return { matches: 1, x, y };
}

async function click(s, ui, pattern, beforePress) {
  await verify(s, ui);
  const at = await ui.read(widgets, { select: pattern.source, allowResult: !!s.submitted });
  if (at.matches !== 1 || at.blocked || !Number.isFinite(at.x))
    fail('Missing, ambiguous or covered control.');
  const pos = { x: at.x, y: at.y };
  await ui.send('Input.dispatchMouseEvent', { type: 'mouseMoved', ...pos });
  beforePress?.();
  await ui.send('Input.dispatchMouseEvent', {
    type: 'mousePressed',
    ...pos,
    button: 'left',
    buttons: 1,
    clickCount: 1,
  });
  await ui.send('Input.dispatchMouseEvent', {
    type: 'mouseReleased',
    ...pos,
    button: 'left',
    buttons: 0,
    clickCount: 1,
  });
}

const menuName =
  /^(?:\u6253\u5f00\u8f93\u5165\u83dc\u5355\uff0c\u4ee5\u9009\u62e9\u5de5\u5177\u548c\u4e0a\u4f20\u5185\u5bb9\u7c7b\u578b|\u4e0a\u4f20\u548c\u5de5\u5177|\u5de5\u5177|Uploads? and tools|Open input menu to select tools and upload types|Tools)$/i;
const imageName =
  /^(?:image_create\s+)?(?:\u5236\u4f5c\u56fe\u7247|\u751f\u6210\s*\u56fe\u7247|\u521b\u5efa\u56fe\u7247|\u751f\u6210\u56fe\u50cf|\u521b\u5efa\u56fe\u50cf|\u5236\u4f5c\u56fe\u50cf|Create images?|Generate images?)$/i;
const isEnabled = (panel, re) =>
  panel.controls.filter((c) => re.test(c.name) && !c.disabled && c.hit).length === 1;
async function chooseImage(s, ui, state) {
  if (s.filesChosen || !state.empty) fail('This is not a new image request.');
  let panel = await ui.read(widgets);
  if (isEnabled(panel, selectedTool)) {
    s.imageSelected = true;
    return { action: 'selected_image_mode', ...panel };
  }
  if (!isEnabled(panel, imageName) && !panel.menuOpen) {
    await click(s, ui, menuName);
    await wait(500);
    panel = await ui.read(widgets);
  }
  if (!isEnabled(panel, imageName)) return { action: 'check_image_choice', ...panel };
  await click(s, ui, imageName);
  await wait(800);
  const selected = await ui.read(widgets);
  s.imageSelected = isEnabled(selected, selectedTool);
  return { action: s.imageSelected ? 'selected_image_mode' : 'check_image_choice', ...selected };
}

const selectedTool =
  /^(?:\u53d6\u6d88\u9009\u62e9[\u201c"']?(?:\u521b\u4f5c\u56fe\u7247|\u751f\u6210\u56fe\u7247|\u521b\u5efa\u56fe\u7247)[\u201d"']?|Deselect [\u201c"']?(?:Create images?|Generate images?)[\u201d"']?)$/i;
const uploadName =
  /^(?:Upload files?(?:\. Documents, data, code files)?|\u4e0a\u4f20\u6587\u4ef6|\u4ece\u7535\u8111\u4e0a\u4f20|\u4e0a\u4f20\u56fe\u7247|Upload from (?:computer|device))$/i;
const sendName =
  /^(?:\u63d0\u4ea4|\u53d1\u9001|\u53d1\u9001\u6d88\u606f|\u53d1\u9001\u63d0\u793a|\u53d1\u9001\u63d0\u793a\u8bcd|\u63d0\u4ea4\u63d0\u793a|Send|Send message|Submit|Send prompt)$/i;
function attachmentView({ names }) {
  const shown = (el) => !!el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
  const all = (sel) => [...document.querySelectorAll(sel)].filter(shown);
  const label = (el) =>
    [el.getAttribute('aria-label'), el.getAttribute('title'), el.getAttribute('alt')]
      .filter(Boolean)
      .join(' ');
  const controls = all('button,[role=button]');
  const removals = controls.filter(
    (el) =>
      /^(?:\u79fb\u9664|\u5220\u9664|\u53d6\u6d88\u4e0a\u4f20|Remove|Delete attachment|Cancel upload)/i.test(label(el)) &&
      !/\u5de5\u5177|\u5bf9\u8bdd|\u804a\u5929|Tool|chat/i.test(label(el))
  );
  const images = all('img').filter((im) => im.complete && im.naturalWidth > 0);
  const local = images.filter((im) => /^(?:blob:|data:image\/)/.test(im.src));
  const base = (n) => n.replace(/\.(?:png|jpe?g|webp)$/i, '').toLowerCase();
  const files = names.map((n) =>
    [...controls, ...images].some((el) => {
      const item = label(el)
        .replace(/^(?:\u79fb\u9664|Remove)\s*["\u201c\u201d]?/i, '')
        .replace(/["\u201c\u201d]$/, '');
      return /\.(?:png|jpe?g|webp)$/i.test(item) && base(item) === base(n);
    })
  );
  const previews = all(
    'uploader-file-preview,file-preview,upload-file-preview,attachment-preview,[data-test-id="file-preview"]'
  );
  const busy =
    all('[role=progressbar],mat-progress-spinner').length > 0 ||
    all('[role=alert],[role=status]').some((e) =>
      /\u6b63\u5728\u4e0a\u4f20|\u4e0a\u4f20\u5931\u8d25|\u65e0\u6cd5\u4e0a\u4f20|\u6b63\u5728\u5904\u7406\u6587\u4ef6|Uploading|Upload failed|Can't upload|Processing file/i.test(
        e.innerText
      )
    );
  return {
    removals: removals.length,
    named: files,
    local: local.length,
    previews: previews.length,
    busy,
    previewTags: local
      .slice(0, 6)
      .map((im) => [im.parentElement?.localName, im.parentElement?.parentElement?.localName]),
  };
}

async function checkFiles(s, ui) {
  const names = s.job.files.map((file) => path.basename(file));
  if (new Set(names.map((n) => path.parse(n).name.toLowerCase())).size !== names.length)
    fail('Attachment basenames must be distinct.');
  const a = await ui.read(attachmentView, { names });
  a.ready =
    !!s.filesChosen &&
    !a.busy &&
    a.removals === names.length &&
    a.named.every(Boolean) &&
    a.local - (s.before?.local || 0) === names.length;
  return a;
}

function acceptsFiles(accept, files) {
  if (!accept?.trim()) return true;
  const values = accept
    .toLowerCase()
    .split(',')
    .map((x) => x.trim());
  return files.every((file) => {
    const ext = path.extname(file).toLowerCase();
    const mime = {
      '.png': 'image/png',
      '.webp': 'image/webp',
      '.jpg': 'image/jpeg',
      '.jpeg': 'image/jpeg',
    }[ext];
    return !!mime && [ext, mime, 'image/*', '*/*'].some((v) => values.includes(v));
  });
}

async function upload(s, ui, state, ops) {
  if (!state.empty || s.filesChosen || !s.imageSelected) fail('Image request is not empty.');
  ops.verifyFiles(s);
  s.before = await checkFiles(s, ui);
  if (s.before.busy || s.before.previews || s.before.removals || s.before.named.some(Boolean))
    return { action: 'prior_attachments_or_busy', before: s.before };
  let panel = await ui.read(widgets);
  if (!isEnabled(panel, selectedTool)) fail('Image mode is not active.');
  if (!isEnabled(panel, uploadName) && !panel.menuOpen) {
    await click(s, ui, menuName);
    await wait(600);
    panel = await ui.read(widgets);
  }
  if (!isEnabled(panel, uploadName)) return { action: 'inspect_upload_control', ...panel };
  let chooser;
  ui.on('Page.fileChooserOpened', (e) => {
    chooser = e;
  });
  await ui.send('Page.enable');
  await ui.send('Page.setInterceptFileChooserDialog', { enabled: true });
  try {
    await click(s, ui, uploadName);
    for (let i = 0; i < 50 && !chooser; i++) await wait(120);
    if (!chooser?.backendNodeId) fail('Chrome did not return the selected file input.');
    if (s.job.files.length > 1 && chooser.mode !== 'selectMultiple')
      fail('The file chooser does not support multiple files.');
    const backendNodeId = chooser.backendNodeId;
    const { node } = await ui.send('DOM.describeNode', { backendNodeId, depth: 0 });
    const attributes = node.attributes || [],
      at = (key) => (attributes.indexOf(key) >= 0 ? attributes[attributes.indexOf(key) + 1] : '');
    if (
      node.localName !== 'input' ||
      at('type') !== 'file' ||
      (node.frameId && node.frameId !== chooser.frameId)
    )
      fail('Unexpected chooser element.');
    const accept = at('accept');
    if (!acceptsFiles(accept, s.job.files))
      fail('The selected input does not accept every reference format.');
    const current = await verify(s, ui);
    if (!current.empty || !isEnabled(await ui.read(widgets), selectedTool))
      fail('Image mode or draft changed.');
    ops.verifyFiles(s);
    s.filesChosen = true;
    await ui.send('DOM.setFileInputFiles', { backendNodeId, files: s.job.files }, 15000);
  } finally {
    await ui.send('Page.setInterceptFileChooserDialog', { enabled: false }).catch(() => {});
    await ui.send('Page.disable').catch(() => {});
  }
  return null;
}

const ratioLabel = /^(?:\u5bbd\u9ad8\u6bd4|Aspect ratio)[\uff0c,\uff1a: ]+\s*16:9$/i;
function promptStatus({ prompt }) {
  const editors = [...document.querySelectorAll('[contenteditable=true],textarea')].filter(
    (el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible'
  );
  if (editors.length !== 1) return { focused: false, equal: false };
  const edit = editors[0],
    text = edit.value ?? edit.innerText ?? '';
  const norm = (s) => s.normalize('NFC').replace(/\r/g, '').replace(/\n+/g, '\n').trim();
  return {
    focused: edit === document.activeElement || edit.contains(document.activeElement),
    characters: text.trim().length,
    empty: !text.trim(),
    equal: norm(text) === norm(prompt),
  };
}

async function submit(s, ui, ops) {
  if (!s.prepared || s.submitted || !s.filesChosen || !s.imageSelected)
    fail('No prepared image request.');
  ops.verifyFiles(s);
  await verify(s, ui, true);
  const files = await checkFiles(s, ui);
  const panel = await ui.read(widgets);
  if (!files.ready || ![selectedTool, ratioLabel, sendName].every((re) => isEnabled(panel, re)))
    fail('Attachments, image tool, aspect ratio or send state changed.');
  if (!(await ui.read(promptStatus, { prompt: s.job.draft.prompt })).equal) fail('The prompt changed.');
  // Reserve the fingerprint before the first irreversible UI event.
  await click(s, ui, sendName, () => {
    ops.record(s.job, 'submitting');
    s.submitted = true;
  });
  ops.record(s.job, 'sent');
  return { action: 'sent', step: s.job.step, requests: 1 };
}

async function prepare(s, ui, state, ops) {
  if (!s.filesChosen) {
    const result = await upload(s, ui, state, ops);
    if (result) return result;
  }
  await verify(s, ui);
  let files,
    steady = 0;
  const deadline = Date.now() + 35000;
  do {
    await wait(550);
    files = await checkFiles(s, ui);
    steady = files.ready ? steady + 1 : 0;
  } while (steady < 3 && Date.now() < deadline);
  if (steady < 3) return { action: 'verify_upload', files };
  let panel = await ui.read(widgets);
  if (!s.ratioSet && !panel.menuOpen && isEnabled(panel, /^(\u5bbd\u9ad8\u6bd4|Aspect ratio)$/i)) {
    await click(s, ui, /^(\u5bbd\u9ad8\u6bd4|Aspect ratio)$/i);
    await wait(650);
  }
  panel = await ui.read(widgets);
  const wide = /^(?:crop_16_9\s+)?16:9(?:\s+check(?:_small)?)?$/;
  if (!s.ratioSet && s.job.ratio === '16:9' && isEnabled(panel, wide)) {
    await click(s, ui, wide);
    await wait(700);
    s.ratioSet = true;
  }
  const checked = await ui.read(widgets);
  if (!isEnabled(checked, ratioLabel) || !isEnabled(checked, selectedTool))
    return { action: 'check_aspect_ratio', files, ...checked };
  ops.verifyFiles(s);
  const current = await verify(s, ui);
  const draft = { prompt: s.job.draft.prompt };
  if (current.empty) {
    await click(s, ui, /__EDITOR__/);
    const focus = await ui.read(promptStatus, draft);
    if (!focus.focused || !focus.empty) fail('The empty composer does not have focus.');
    await ui.send('Input.insertText', { text: draft.prompt });
    await wait(600);
  }
  const after = await ui.read(promptStatus, draft);
  const final = await ui.read(widgets);
  const sent = await checkFiles(s, ui);
  const valid = {
    verified: after.equal,
    sendEnabled: isEnabled(final, sendName),
    tool: isEnabled(final, selectedTool),
    ratio: isEnabled(final, ratioLabel),
    filesReady: sent.ready,
  };
  s.prepared = Object.values(valid).every(Boolean);
  return {
    action: s.prepared ? 'prepared' : 'check_draft',
    ...valid,
    characters: after.characters,
    files: sent.named.length,
  };
}

function turnInfo({ begin, mode, expectedPath }) {
  if (expectedPath && location.pathname !== expectedPath) return { wrongPage: true };
  if (!/^\/(?:u\/\d+\/)?app(?:\/[a-z0-9_-]+)?\/?$/i.test(location.pathname)) return { wrongPage: true };
  const visible = (el) =>
    el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible';
  const all = (sel, el = document) => [...el.querySelectorAll(sel)].filter(visible);
  const label = (el) =>
    (el.getAttribute('aria-label') || el.title || el.innerText || '').trim().replace(/\s+/g, ' ');
  const compact = (s) => s.replace(/\s+/g, '').normalize('NFC');
  const users = all('user-query,[data-testid="user-query"],[data-test-id="user-query"]'),
    responses = all('model-response,[data-testid="model-response"],[data-test-id="model-response"]');
  const status = {
    queries: users.length,
    responses: responses.length,
    busy: all('button,[role=button]').some((el) =>
      /^(?:\u505c\u6b62(?:\u56de\u7b54|\u751f\u6210|\u56de\u590d)?|Stop(?: response| generating)?)$/i.test(label(el))
    ),
  };
  status.promptMatches =
    users.length === 1 && compact(users[0].innerText || '').includes(compact(begin));
  if (!status.promptMatches || responses.length !== 1) return status;
  const response = responses[0];
  const text = response.innerText || '';
  status.limit = /\u8d85\u51fa.{0,10}\u9650\u989d|\u5df2\u8fbe\u5230.{0,12}\u4e0a\u9650|reached.{0,14}limit/i.test(text);
  status.error =
    /\u51fa\u4e86\u70b9\u95ee\u9898|\u65e0\u6cd5\u751f\u6210|\u751f\u6210\u5931\u8d25|\u53d1\u751f\u9519\u8bef|Something went wrong|unable to generate|couldn.t generate/i.test(
      text
    );
  const images = all('img', response).filter(
    (im) => im.complete && im.naturalWidth >= 256 && im.naturalHeight >= 144
  );
  status.images = images.map((i) => [i.naturalWidth, i.naturalHeight]);
  status.actions = all('button,[role=button]', response)
    .map(label)
    .filter((n) => /^(?:\u4e0b\u8f7d|\u4fdd\u5b58|Download|Save)/i.test(n) && n.length < 80);
  if (images.length === 1 && mode === 'hover') {
    const im = images[0];
    im.scrollIntoView({ block: 'center', behavior: 'instant' });
    const r = im.getBoundingClientRect();
    const x = r.left + r.width / 2,
      y = Math.max(10, Math.min(innerHeight - 30, r.top + r.height / 2));
    if (x >= 0 && x < innerWidth && y >= r.top && y <= r.bottom) status.hover = { x, y };
  }
  return status;
}

async function result(s, ui, mode = 'read') {
  if (!s.submitted) fail('No recorded submission in this session.');
  await verify(s, ui, false);
  if (s.conversation && s.conversation !== new URL(s.page.url()).pathname) changedRoute();
  const state = await ui.read(turnInfo, {
    begin: s.job.draft.prompt.slice(0, 24),
    mode,
    expectedPath: s.conversation,
  });
  if (state.wrongPage) changedRoute();
  const id = new URL(s.page.url()).pathname;
  const isChat = pageScope(s.page.url()) === 'conversation';
  if (isChat && state.promptMatches && !s.conversation) s.conversation = id;
  state.ready = !!(
    isChat &&
    s.conversation === id &&
    state.promptMatches &&
    state.responses === 1 &&
    !state.limit &&
    !state.error &&
    !state.busy &&
    state.images?.length === 1
  );
  return { ...state, isChat };
}

const saveImage =
  /^(?:download\s+)?(?:\u4e0b\u8f7d|\u4e0b\u8f7d\u5b8c\u6574\u5c3a\u5bf8(?:\u7684\u56fe\u7247)?|\u4e0b\u8f7d\u539f\u56fe|Download(?: full size(?: image)?)?)$/i;
const moreImage = /^(?:\u66f4\u591a\u9009\u9879|More options)$/i;
async function download(s, ui, ops) {
  if (s.downloaded) fail('This image was already downloaded.');
  if (s.downloading) return finishDownload(s, ops);
  const state = await result(s, ui);
  if (!state.ready) fail('No completed image for this request.');
  let panel = await ui.read(widgets, { allowResult: true });
  if (!isEnabled(panel, saveImage)) {
    const view = await result(s, ui, 'hover');
    if (!view.ready || !view.hover) fail('No unique output in view.');
    await ui.send('Input.dispatchMouseEvent', { type: 'mouseMoved', ...view.hover });
    await wait(1000);
    panel = await ui.read(widgets, { allowResult: true });
    if (!isEnabled(panel, saveImage) && !panel.menuOpen && isEnabled(panel, moreImage)) {
      const check = await result(s, ui);
      if (!check.ready) return { check };
      await click(s, ui, moreImage);
      await wait(750);
      panel = await ui.read(widgets, { allowResult: true });
    }
  }
  if (!isEnabled(panel, saveImage)) return { action: 'inspect_download_menu', ...panel };
  const choice = panel.controls.find((c) => saveImage.test(c.name));
  if (!choice.menu || choice.role !== 'menuitem') fail('No verified image download menu.');
  if (!(await result(s, ui)).ready) fail('The selected image changed.');
  s.expectedSize = state.images[0];
  ui.on('Page.downloadWillBegin', (event) => {
    const file = path.basename(event.suggestedFilename || '');
    if (/^[^\\/:*?"<>|]+\.(?:png|jpe?g|webp)$/i.test(file)) s.downloadName = file;
  });
  await ui.send('Page.enable');
  try {
    await click(s, ui, saveImage, () => {
      s.downloading = true;
      s.downloadSince = Date.now();
    });
    for (let n = 0; n < 32 && !s.downloadName; n++) await wait(250);
  } finally {
    await ui.send('Page.disable').catch(() => {});
  }
  return finishDownload(s, ops);
}

async function finishDownload(s, ops) {
  const dir = path.resolve(
    process.env.GEMINI_DOWNLOADS || path.join(require('node:os').homedir(), 'Downloads')
  );
  const since = s.downloadSince;
  if (!s.downloadName || !/^Gemini[-_ ]/i.test(s.downloadName) || !fs.existsSync(dir))
    return { action: 'check_browser_download', suggestedName: !!s.downloadName, since };
  const parsed = path.parse(s.downloadName);
  const matchName = (file) =>
    file === s.downloadName ||
    (file.startsWith(parsed.name + ' (') &&
      file.endsWith(parsed.ext) &&
      /^\s\(\d+\)$/.test(file.slice(parsed.name.length, -parsed.ext.length)));
  for (let retry = 0; retry < 25; retry++) {
    const fresh = fs
      .readdirSync(dir, { withFileTypes: true })
      .filter((d) => d.isFile() && matchName(d.name))
      .map((d) => path.join(dir, d.name))
      .filter((file) => {
        const stat = fs.statSync(file, { throwIfNoEntry: false });
        return stat && stat.birthtimeMs >= since - 1500 && stat.mtimeMs >= since - 1500 && stat.size > 0;
      });
    if (fresh.length > 1) fail('More than one fresh file matches the download event.');
    if (fresh.length === 1) {
      const file = fresh[0];
      if (fs.realpathSync(path.dirname(file)) !== path.dirname(fs.realpathSync(file)))
        fail('Unexpected download location.');
      const info = ops.checkImage(file);
      const [w, h] = s.expectedSize;
      if (info.w < w || info.h < h || Math.abs(info.w / info.h / (w / h) - 1) > 0.01)
        fail('Download and displayed result have different dimensions.');
      return ops.preserve(s, file);
    }
    await wait(400);
  }
  return { action: 'check_browser_download', suggestedName: true, since };
}

async function run(cmd, s, ops) {
  s.receiptFile = ops.receipt(s.job);
  return s.page.use(async (ui) => {
    const state = await verify(s, ui);
    if (cmd === 'controls')
      return {
        ...(await ui.read(widgets, { allowResult: !!s.submitted })),
        ...(!s.submitted ? { files: await checkFiles(s, ui) } : {}),
      };
    if (cmd === 'image') return chooseImage(s, ui, state);
    if (cmd === 'prepare') return prepare(s, ui, state, ops);
    if (cmd === 'submit') return submit(s, ui, ops);
    if (cmd === 'result') return result(s, ui);
    if (cmd === 'download') return download(s, ui, ops);
    fail('This action is not ready.');
  });
}
module.exports = { run, acceptsFiles, turnInfo, attachmentView, finishDownload };
