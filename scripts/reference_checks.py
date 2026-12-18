"""Render requested turnarounds and check relocated FBX appearance against the Blender file."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageDraw, ImageFont


def difference(a, b):
    """Compare opacity and visible color independently of RGB hidden under transparent pixels."""
    if a.size != b.size:
        raise ValueError("Preview dimensions changed")
    alpha_a, alpha_b = a.getchannel("A"), b.getchannel("A")
    delta = ImageChops.difference(alpha_a, alpha_b)
    for left, right in zip(a.split()[:3], b.split()[:3]):
        change = ImageChops.difference(ImageChops.multiply(left, alpha_a),
                                       ImageChops.multiply(right, alpha_b))
        delta = ImageChops.lighter(delta, change)
    visible = sum(ImageChops.lighter(alpha_a, alpha_b).histogram()[1:])
    if not visible:
        raise ValueError("Empty model preview")
    changed = sum(delta.histogram()[13:])
    return {"visible_pixels": visible, "changed_pixels": changed, "fraction": changed / visible}


def render(blender, source, dest, *options):
    command = [sys.executable, str(Path(__file__).with_name("prep.py")), "study", str(source),
               str(dest), "--blender", blender, "--front=-Y", *options]
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace")
    if proc.returncode:
        raise ValueError(f"Could not render {source.name}. {proc.stdout[-1400:]}")
    return json.loads((dest / "study.json").read_text(encoding="utf-8"))


def render_and_compare(blender, folder, report, game=None):
    """Render at the known reference orientation. Never edit the source or keep an FBX import cache."""
    blend, fbx = folder / report["blend"], folder / report["fbx"]["file"]
    views = folder / "views"
    clean = render(blender, blend, views, "--width", "3072", "--samples", "32")
    checks = {}
    attached = views / "attachments"
    options = ["--include", "*", "--width", "1536", "--samples", "8"]
    original = render(blender, blend, attached, *options)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        isolated = Path(tmp) / fbx.name
        shutil.copyfile(fbx, isolated)
        dest = Path(tmp) / "imported"
        imported = render(blender, isolated, dest, *options)
        for info in (clean, original, imported):
            for message in info["warnings"]:
                warning = f"{info['source']}: {message}"
                if warning not in report["warnings"]:
                    report["warnings"].append(warning)
        for info in (original, imported):
            if set(info["selected"]) != set(report["objects"]):
                raise ValueError(f"Missing visible objects in {info['source']}")
        for side in ("front", "left", "back"):
            rel = f"flat/{side}.png"
            with Image.open(attached / rel) as a, Image.open(dest / rel) as b:
                checks[side] = difference(a, b)
            # Allow subpixel rasterization differences after the FBX round trip.
            if checks[side]["fraction"] > 0.005:
                report["warnings"].append(f"{fbx.name}: check {side} color and opacity against the Blender file")
    result = {"preview": "views/preview.png", "attachments": "views/attachments/preview.png",
              "selected": clean["selected"], "fbx_comparison": checks}
    if game:
        # Keep the independent FBX comparison on the original flat images.
        if not report.get("game_shader"):
            raise ValueError("No supported game materials. Check the shader bundles or use --shading figure")
        flags = ["--shading", "game", "--game-light", game["light"],
                 "--outline-width", str(game["outline"])]
        def draw(base, selected, *args):
            dest = base / "game"
            study = render(blender, blend, dest, *flags, *args)
            if set(study["selected"]) != set(selected["selected"]) or not study["shading"]["reopened"]:
                raise ValueError("The game render copy did not match the original selection")
            for warning in study["warnings"]:
                if warning not in report["warnings"]:
                    report["warnings"].append(warning)
            return {key: (dest / path).relative_to(folder).as_posix()
                    for key, path in study["outputs"].items()}

        result["game"] = draw(views, clean, "--width", "3072", "--samples", "32")
        if set(clean["selected"]) != set(original["selected"]):
            result["game_attachments"] = draw(attached, original, *options)
        else:
            result["game_attachments"] = result["game"]
    return result


def comparison_sheet(folder, variants, game=False):
    """Align the front views on one baseline at a common number of pixels per model unit."""
    items = []
    for item in variants:
        root = folder / item["folder"] / "views"
        if game:
            root = root / "game"
        report = json.loads((root / "study.json").read_text(encoding="utf-8"))
        path = root / ("angles" if game else "shaded") / "front.png"
        with Image.open(path) as im:
            unit = report["camera"]["ortho_scale"] / im.height
            bounds = im.getchannel("A").getbbox()
            if not bounds or unit <= 0:
                raise ValueError(f"Invalid comparison view for {item['folder']}")
            w, h = bounds[2] - bounds[0], bounds[3] - bounds[1]
            items.append((item, path, bounds, unit, min(416 / w, 600 / h) / unit))
    scale = min(data[-1] for data in items)
    cols = min(4, len(items))
    canvas = Image.new("RGB", (480 * cols, 760 * ((len(items) + cols - 1) // cols)), "#edf1f5")
    draw = ImageDraw.Draw(canvas)
    try:
        title, caption = ImageFont.load_default(size=24), ImageFont.load_default(size=17)
    except TypeError:  # Pillow 10.0
        title = caption = ImageFont.load_default()
    for i, (item, path, bounds, unit, _) in enumerate(items):
        cx, ground = (i % cols) * 480 + 240, (i // cols) * 760 + 640
        with Image.open(path) as image:
            tile = image.crop(bounds)
            size = tuple(max(1, round(n * scale * unit)) for n in tile.size)
            tile = tile.resize(size, Image.Resampling.LANCZOS)
        canvas.paste(tile, (cx - tile.width // 2, ground - tile.height), tile)
        draw.line((cx - 224, ground, cx + 224, ground), fill="#bfccda", width=2)
        label = item["names"].get("en", item["key"])
        if item["cafe"]:
            label += " / Cafe"
        if not label.isascii() or draw.textlength(label, font=title) > 450:
            label = item["key"]
        draw.text((cx, ground + 40), label, font=title, anchor="mm", fill="#182c45")
        draw.text((cx, ground + 83), item["folder"], font=caption, anchor="mm", fill="#4f6b8d")
    filename = "game-comparison.png" if game else "comparison.png"
    with (folder / filename).open("xb") as stream:
        canvas.save(stream, "PNG")
    return filename
