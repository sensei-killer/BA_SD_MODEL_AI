'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { spawnSync } = require('node:child_process');
const { textError } = require('./gemini-web');
const fail = (message) => {
  throw textError(message);
};

function receipt(job) {
  return path.join(
    job.root,
    'checks',
    'gemini-' + job.step + '-' + job.draft.fingerprint.slice(0, 16) + '.json'
  );
}
function record(job, stage, extra = {}) {
  const file = receipt(job);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  if (fs.realpathSync(path.dirname(file)) !== path.dirname(file)) fail('Unexpected check directory.');
  const data = {
    version: 1,
    step: job.step,
    fingerprint: job.draft.fingerprint,
    stage,
    time: new Date().toISOString(),
    ...extra,
  };
  if (stage === 'submitting') {
    try {
      fs.writeFileSync(file, JSON.stringify(data, null, 2) + '\n', { flag: 'wx' });
    } catch (e) {
      if (e.code === 'EEXIST') fail('This request is already recorded. Check Gemini before retrying.');
      throw e;
    }
  } else {
    const temp = file + '.' + crypto.randomUUID() + '.tmp';
    fs.writeFileSync(temp, JSON.stringify(data, null, 2) + '\n', { flag: 'wx' });
    fs.renameSync(temp, file);
  }
}
function verifyFiles(s) {
  const current = s.loadJob(s.job.manifest, s.job.step);
  if (
    current.draft.fingerprint !== s.job.draft.fingerprint ||
    current.root !== s.job.root ||
    current.files.length !== s.job.files.length ||
    current.files.some((file, i) => file !== s.job.files[i])
  )
    fail('The prompt or attachments changed.');
}

function checkImage(file) {
  const py =
    'from PIL import Image,ImageOps\nimport json,sys\nwith Image.open(sys.argv[1]) as i:\n fmt=i.format\n i.verify()\nwith Image.open(sys.argv[1]) as i:\n i.load()\n print(json.dumps([fmt,*ImageOps.exif_transpose(i).size]))';
  const got = spawnSync('python', ['-B', '-c', py, file], { encoding: 'utf8', windowsHide: true });
  if (got.status !== 0) fail('Could not decode the original image.');
  const [fmt, w, h] = JSON.parse(got.stdout);
  const ext = { PNG: 'png', JPEG: 'jpg', WEBP: 'webp' }[fmt];
  if (!ext || w < 256 || h < 144) fail('Unsupported or tiny download.');
  return {
    w,
    h,
    ext,
    ratioOK: Math.abs(w / h / (16 / 9) - 1) <= 0.01,
    meanColumnWidth: Math.floor(w / 3),
  };
}
function preserve(s, temp) {
  const info = checkImage(temp);
  const digest = crypto.createHash('sha256').update(fs.readFileSync(temp)).digest('hex');
  if (s.job.draft.attachments.some((item) => item.sha256 === digest))
    fail('The downloaded file matches an input.');
  const dir = path.join(s.job.root, 'originals');
  fs.mkdirSync(dir, { recursive: true });
  if (fs.realpathSync(dir) !== dir) fail('Unexpected output directory.');
  const name = s.job.step + '.' + info.ext;
  fs.copyFileSync(temp, path.join(dir, name), fs.constants.COPYFILE_EXCL);
  record(s.job, 'downloaded', { file: 'originals/' + name, sha256: digest, ...info });
  s.downloaded = true;
  return { action: 'downloaded', file: name, ...info };
}

async function run(cmd, s) {
  return require('./gemini-target-actions').run(cmd, s, {
    verifyFiles,
    receipt,
    record,
    preserve,
    checkImage,
  });
}
module.exports = { run, record, receipt, verifyFiles, checkImage, preserve };
