#!/usr/bin/env python3
"""Read-only Gemini web handoff. No web client, credentials or provider calls.

Use a project-local manifest with ordered inputs. @name means the reviewed
sheet for name, never the last reply in a chat or an unreviewed download.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


def local(root: Path, name: str) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Not a project file: {name}")
    return path


def read_image(path: Path, root: Path, ratio: float | None = None) -> dict:
    if path.suffix.lower() not in FORMATS or not path.is_file():
        raise ValueError(f"Missing or unsupported image: {path.name}")
    if path.stat().st_size > 100_000_000:
        raise ValueError(f"Image exceeds the local 100 MB limit: {path.name}")
    with Image.open(path) as image:
        if image.format != FORMATS[path.suffix.lower()] or getattr(image, "is_animated", False):
            raise ValueError(f"Expected a single still image: {path.name}")
        image.verify()
    with Image.open(path) as image:
        width, height = ImageOps.exif_transpose(image).size
    if ratio and abs((width / height) / ratio - 1) > 0.01:
        raise ValueError(f"Unexpected sheet ratio: {path.name} ({width} x {height})")
    return {"file": path.relative_to(root).as_posix(), "size": [width, height],
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def sheet(root: Path, folder: str, key: str, ratio: float) -> dict | None:
    directory = local(root, folder)
    files = [file for file in directory.glob(key + ".*")
             if file.stem == key and file.suffix.lower() in FORMATS]
    if len(files) > 1:
        raise ValueError(f"Ambiguous {folder} image for {key}")
    if files:
        return read_image(local(root, folder + "/" + files[0].name), root, ratio)
    return None


def read_prompt(root: Path, key: str) -> str:
    """Require one unambiguous UTF-8 prompt, including legacy localized files."""
    options = [local(root, f"prompts/{key}{suffix}") for suffix in (".txt", ".en.txt", ".zh.txt")]
    found = [item for item in options if item.is_file()]
    if len(found) != 1:
        raise ValueError(f"Expected exactly one prompt for {key}")
    return found[0].read_text(encoding="utf-8-sig").strip()


def inspect_queue(manifest: Path, draft: str | None = None) -> dict:
    manifest = manifest.resolve(strict=True)
    root = manifest.parent
    spec = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict) or not isinstance(spec.get("steps"), list) or not spec["steps"]:
        raise ValueError("Expected a nonempty list of steps")
    ratio = spec.get("ratio")
    if not isinstance(ratio, str) or not re.fullmatch(r"[1-9]\d*:[1-9]\d*", ratio):
        raise ValueError("Expected an aspect ratio such as 16:9")
    w, h = map(int, ratio.split(":"))
    result = {"providerCall": "blocked", "ratio": ratio, "steps": []}
    accepted, known = {}, set()
    for step in spec["steps"]:
        if not isinstance(step, dict):
            raise ValueError("Invalid step")
        key, inputs = step.get("id"), step.get("inputs")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9_-]+", key) or key in accepted:
            raise ValueError(f"Invalid or repeated step: {key}")
        if not isinstance(inputs, list) or not 1 <= len(inputs) <= 10:
            raise ValueError(f"Expected 1 to 10 references for {key}")
        prompt = read_prompt(root, key)
        if ratio not in prompt:
            raise ValueError(f"Expected {ratio} in prompt for {key}")
        refs, missing = [], []
        for item in inputs:
            if not isinstance(item, str):
                raise ValueError(f"Invalid input in {key}")
            if item.startswith("@") and item[1:] in accepted:
                parent = accepted[item[1:]]
                if parent:
                    refs.append(parent)
                else:
                    missing.append(item[1:])
            elif re.fullmatch(r"refs/[a-zA-Z0-9_.-]+", item):
                refs.append(read_image(local(root, item), root))
            else:
                raise ValueError(f"Invalid reference or forward dependency: {item}")
        hashes = [r["sha256"] for r in refs]
        if len(set(hashes)) != len(hashes):
            raise ValueError(f"Duplicate references for {key}")
        stems = [Path(ref["file"]).stem.casefold() for ref in refs]
        if len(set(stems)) != len(stems):
            raise ValueError(f"Attachment basenames must be distinct for {key}")
        output = sheet(root, "sheets", key, w / h)
        raw = None if output else sheet(root, "originals", key, w / h)
        known.update(hashes)
        candidate = output or raw
        if candidate:
            if candidate["sha256"] in known:
                raise ValueError(f"Reference or previous output reused for {key}")
            known.add(candidate["sha256"])
        if output and missing:
            raise ValueError(f"Reviewed sheet has missing parents: {key}")
        accepted[key] = output
        state = "waiting" if missing else "prepared"
        if candidate:
            state = "reviewed" if output else "review_download"
        row = {"id": key, "state": state, "refs": [r["file"] for r in refs], "waitingFor": missing}
        if candidate:
            row["size"] = candidate["size"]
            if row["size"][0] // 3 < 512:
                row["warning"] = "Average column width is below 512 px. Check the full-size download."
        result["steps"].append(row)
        if key == draft:
            if state != "prepared":
                raise ValueError(f"{key} is {state}. No draft prepared.")
            signature = json.dumps([key, ratio, prompt, hashes], ensure_ascii=False)
            result["draft"] = {"prompt": prompt, "attachments": refs,
                               "context": "edit_explicit_parent" if any(i.startswith("@") for i in inputs)
                               else "new_chat",
                               "fingerprint": hashlib.sha256(signature.encode()).hexdigest()}
    if draft is not None and "draft" not in result:
        raise ValueError(f"Unknown step: {draft}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--draft", help="Include one ready prompt and its exact attachment list")
    args = parser.parse_args()
    try:
        report = inspect_queue(args.manifest, args.draft)
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        print(json.dumps({"providerCall": "blocked", "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
