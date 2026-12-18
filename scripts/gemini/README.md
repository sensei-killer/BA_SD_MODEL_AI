# Gemini image sheets in Chrome

This optional tool prepares and submits one authorized 16:9 image request in an existing, signed-in Chrome window. It can edit a reviewed sheet using a separate material reference. It does not select a specific image engine, launch a browser, install an extension, change settings, copy profiles, or use an API key.

## Install the optional browser component

Run these commands at the repository root. Use Python 3.11 or later, Pillow, Node.js 22 or later, and Chrome with permission to connect to the running browser. The browser component has its own locked dependency. The Python manifest check works without Node.js or Chrome.

```sh
python -m pip install -r requirements.txt
npm ci --prefix scripts/gemini --ignore-scripts
```

Keep job folders, artwork, account details, prompts, and receipts outside the checkout or in the ignored `work/` folder. Confirm permission to upload these exact files and use the selected account's quota before sending anything. Chrome's permission dialog can grant access beyond Gemini. The operator must approve it directly in Chrome.

## Describe the job

Place `gemini.web.json` beside the job's private `refs/`, `prompts/`, `sheets/`, `originals/`, and `checks/` directories. Use one manifest per revision. This two-step example produces a flat-color master and a shaded modeling reference.

```json
{
  "ratio": "16:9",
  "steps": [
    {"id": "01-base-color", "inputs": ["refs/design.png", "refs/game-scale.png"]},
    {"id": "02-matcap", "inputs": ["@01-base-color", "refs/finish.png"]}
  ]
}
```

Each step needs one UTF-8 prompt containing the requested ratio. Use `prompts/01-base-color.txt` and `prompts/02-matcap.txt`. A single `.en.txt` or `.zh.txt` file also works. Multiple matching files are ambiguous. Use distinct filenames even when the extensions differ. The web interface may show a JPEG preview for a PNG.

- Prepare [the proportion guide](../../docs/tools.md#proportion-guides) first. Use the clean game sheet as the second input for flat color. Keep the marked overlay local. Check the flat sheet against the measurements before saving it as a parent. Check the material edit against the same measurements and its parent.
- **Use exactly two attachments for the first MatCap edit and every retry.** In this example, `@01-base-color` is the reviewed flat master (Image 1) and `refs/finish.png` combines tight material close-ups (Image 2). Match only the surface finish from Image 2. Keep retries anchored to the reviewed flat master. Check the ordered attachments in the draft before sending.
- Use `refs/` for approved inputs. Use `@id` for an earlier step's reviewed sheet in `sheets/`. References are ordered. A new chat always receives the specified files, including the parent for an edit.
- Use single-frame PNG, JPEG, or WebP images. The local check verifies format, duplicates, dependencies, and sheet dimensions. It permits 1% relative aspect ratio variation for rounding.
- Keep every original download. Inspect its full resolution, orientation, silhouette, and palette. Copy or save a verified version as `sheets/<id>.<ext>` before another step references it. The raw download alone cannot make a step eligible.
- For an outfit, project the source rig into the turnaround camera. Compare hips, knees, ankles, and the ground line in all three views. Keep any existing rest bend. Check for offsets introduced when compositing different sources.

Inspect the queue offline. The second command also returns the selected prompt, ordered inputs, and content fingerprint. Keep that output private.

```sh
python -B scripts/gemini_web.py work/example/gemini.web.json
python -B scripts/gemini_web.py work/example/gemini.web.json --draft 01-base-color
```

## Connect to Chrome

Use the exact display name shown by the Google account control in Gemini. The Chrome profile nickname may differ. Supply it through `GEMINI_EXPECTED_NAME` in the current process or replace the fictional name below. A display name alone cannot distinguish two accounts with the same name. Resolve any ambiguity before uploading.

```powershell
node scripts/gemini/gemini-web.js --diagnose "--account=Example User"
```

Diagnostics start with a read-only scan. They allow only `scan`, `status`, and `quit`. The adapter filters Chrome's list of pages for Gemini app homes, then checks the account control and the availability of a blank composer. Its status report omits account names, addresses, page URLs, and draft text. It never selects a page by foreground focus alone.

| Decision | Action |
| --- | --- |
| `unique` | One matching blank page is available. Only interactive mode pins a page. |
| `no_gemini_home` or `no_verified_account` | Check the account in Chrome. If its conversation is open, interactive mode can open a fresh chat. |
| `no_blank_editor` | Leave drafts and previous messages alone. Use a fresh conversation. |
| `incomplete_scan` | Let the page settle and run `scan` on the same connection. |
| `ambiguous` or `new_chat_mismatch` | Stop. Check the selected account and window before continuing. |

## Run one approved step

```powershell
$manifest = (Resolve-Path "work/example/gemini.web.json").Path
node scripts/gemini/gemini-web.js --reconnect "--account=Example User" "--manifest=$manifest" --step=02-matcap
```

This example requires both the reviewed first sheet and the material close-ups. An interactive session begins with a scan. If there is no matching blank page, enter `new-chat`, then `scan` after the new page loads. This explicit command can check account controls on existing Gemini conversations without reading their messages or drafts. It keeps the original conversation open. The new page must match the verified browser context, account route, target, and account signal. A pinned page cannot be replaced.

Check for `locked: true` and confirm `accountVerified: true` with `status`. Enter `generate-one` for the authorized step. It selects the image tool, uploads only the specified images, verifies previews and prompt text, checks 16:9, sends once, and waits up to six minutes for one stable result. It never advances to another step. During brief route changes it may repeat a read-only check twice. An account change or persistent route mismatch stops the check. A download requires the original pinned conversation.

| Interactive command | Effect |
| --- | --- |
| `scan`, `status` | Check the page selection or session state. |
| `new-chat` | Reuse a suitable blank home or open one from the verified account. No upload. |
| `controls`, `image` | Inspect the composer or activate image creation. |
| `prepare` | **Upload** the selected attachments and insert the local prompt. |
| `submit` | **Send** the verified draft once. This may consume quota. |
| `result`, `download` | Check the response or download the completed image. |
| `wait-result` | Resume checking and downloading a submitted request in the same session without sending it again. |
| `quit` | Disconnect and leave Chrome open. Idle sessions disconnect after 12 minutes. |

The separate actions are useful when diagnosing interface changes. Avoid mixing them with `generate-one` for the same step. If the site changes, a check fails, or a connection drops, inspect the existing request and receipt before doing anything else. Never delete a receipt to force a retry. A reserved receipt means the send may have happened.

The browser's original download stays in place. Set `GEMINI_DOWNLOADS` if Chrome saves outside the default Downloads directory. The adapter matches a fresh file to the page's download event, checks the image, and copies it to `originals/` without overwriting files. Receipts under `checks/` record the step, request fingerprint, status, and downloaded file details. A receipt cannot verify visual quality.

## Offline tests

```sh
npm test --prefix scripts/gemini
python -B -m unittest discover -s tests
```

The tests use fictional accounts, generated image fixtures, and simulated browser events. They never contact a provider.
