"""Local reference inventory and three-view sheet tools. No network access."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageColor, ImageOps, UnidentifiedImageError

if __package__:
    from .game_shader import LIGHTS
    from .game_shader.inputs import load_table
    from .study_maps import prepare_maps
else:
    from game_shader import LIGHTS
    from game_shader.inputs import load_table
    from study_maps import prepare_maps

VIEWS = ("front", "left", "back")
MODELS = {".blend", ".fbx", ".obj", ".gltf", ".glb", ".vrm", ".dae", ".usd", ".usdz"}
IMAGES = {".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".webp", ".bmp", ".dds", ".exr"}
EXCLUDED = {".git", ".venv", "__pycache__", "node_modules"}


def inventory(folder):
    root = Path(folder).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Inventory input must be a directory")
    records, seen = [], {}
    for item in sorted(root.rglob("*")):
        suffix = item.suffix.lower()
        rel = item.relative_to(root)
        if suffix not in MODELS | IMAGES or EXCLUDED.intersection(rel.parts):
            continue
        if item.is_symlink() or not item.is_file() or not item.resolve().is_relative_to(root):
            continue
        with item.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        record = {"path": rel.as_posix(), "bytes": item.stat().st_size, "sha256": digest,
                  "kind": "model" if suffix in MODELS else "image"}
        if digest in seen:
            record["duplicate_of"] = seen[digest]
        else:
            seen[digest] = record["path"]
        if suffix in IMAGES:
            try:
                with Image.open(item) as im:
                    record.update(size=list(im.size), mode=im.mode)
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
                record["inspect"] = "Image header unreadable or unsupported"
        records.append(record)
    return {"files": records}


def read_image(path):
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert("RGBA")


def detect_gutters(sheet, tolerance=20):
    """Find full-height clear columns near the nominal thirds of a plain sheet."""
    if not 0 <= tolerance < 255:
        raise ValueError("Tolerance must be between 0 and 254")
    width, height = sheet.size
    if width < 12:
        raise ValueError("Sheet is too narrow")
    alpha = sheet.getchannel("A")
    corners = [(x, y) for x in (0, width - 1) for y in (0, height - 1)]
    if all(alpha.getpixel(p) <= tolerance for p in corners):
        mask = alpha
    else:
        rgb = sheet.convert("RGB")
        bg = rgb.getpixel((0, 0))
        if any(max(abs(a - b) for a, b in zip(rgb.getpixel(p), bg)) > tolerance
               for p in corners):
            raise ValueError("Background varies. Inspect the sheet and specify --cuts")
        diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg))
        red, green, blue = diff.split()
        mask = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    occupied, _ = mask.point(lambda x: 255 if x > tolerance else 0).getprojection()
    cuts = []
    for target in (width / 3, 2 * width / 3):
        radius = width // 10
        gaps = []
        start = None
        for x in range(int(target) - radius, int(target) + radius + 1):
            if not occupied[x]:
                if start is None:
                    start = x
                gaps.append((x - start + 1, (start + x + 1) // 2))
            else:
                start = None
        length, center = max(gaps, default=(0, 0))
        if length < max(2, width // 500):
            raise ValueError("No clear gutter. Inspect the sheet and specify --cuts")
        cuts.append(center)
    edges = [0, *cuts, width]
    if not all(any(occupied[a:b]) for a, b in zip(edges, edges[1:])):
        raise ValueError("Empty view detected. Inspect the layout and background")
    return cuts


def split_views(sheet, cuts):
    w, h = sheet.size
    a, b = cuts
    if not 0 < a < b < w:
        raise ValueError("Cut positions must satisfy 0 < first < second < width")
    return [sheet.crop((x, 0, y, h)) for x, y in ((0, a), (a, b), (b, w))]


def compose(views, width=3072, background="transparent"):
    if width <= 0 or width % 48 or len(views) != 3:
        raise ValueError("Use three views and a positive width divisible by 48")
    panel, height = width // 3, width * 9 // 16
    scale = min(panel / max(im.width for im in views), height / max(im.height for im in views))
    color = (0, 0, 0, 0) if background == "transparent" else ImageColor.getcolor(background, "RGBA")
    result = Image.new("RGBA", (width, height), color)
    for i, im in enumerate(views):
        size = tuple(max(1, round(v * scale)) for v in im.size)
        tile = im.resize(size, Image.Resampling.LANCZOS)
        result.alpha_composite(tile, (i * panel + (panel - tile.width) // 2, height - tile.height))
    return result


def validate_pair(flat, shaded):
    """Check that each pair has the same visible silhouette and distinct shading."""
    if flat.size != shaded.size:
        raise ValueError("Mismatched render sizes")
    bounds = flat.getchannel("A").getbbox()
    if not bounds:
        raise ValueError("Empty reference render")
    x1, y1, x2, y2 = bounds
    if x1 == 0 or y1 == 0 or x2 == flat.width or y2 == flat.height:
        raise ValueError("Silhouette touches the frame. Check camera framing")
    if ImageChops.difference(flat.getchannel("A"), shaded.getchannel("A")).getbbox():
        raise ValueError("Flat and shaded silhouettes differ. Check the source materials")
    if not ImageChops.difference(flat.convert("RGB"), shaded.convert("RGB")).getbbox():
        raise ValueError("Lighting produced no visible difference")
    return bounds


def study_model(opt):
    if opt.shading == "game":
        if opt.inspect_only or opt.no_auto_maps:
            raise ValueError("Use a game render with explicit bindings, without --inspect-only or --no-auto-maps")
        if opt.outline_width is not None and not 0 <= opt.outline_width <= 6:
            raise ValueError("Use an outline width from 0 to 6")
        if opt.source.suffix.lower() != ".blend":
            raise ValueError("Use the editable .blend for game rendering. Check the FBX separately")
        return game_study(opt)
    if opt.game_inputs or opt.game_light or opt.outline_width is not None:
        raise ValueError("Game material settings require --shading game")
    run_study(opt, opt.output)


def game_study(opt):
    source = opt.source.resolve(strict=True)
    inputs = opt.game_inputs or source.with_name("shader-inputs.json")
    if not inputs.is_file():
        raise ValueError("Provide --game-inputs or use a character export with shader-inputs.json")
    table = load_table(inputs, source)
    target = opt.output.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".game-") as root:
        folder = Path(root) / "render"
        job = Path(root) / "job.json"
        job.write_text(json.dumps(table, allow_nan=False), encoding="utf-8")
        run_study(opt, folder, job)
        report = json.loads((folder / "study.json").read_text(encoding="utf-8"))
        images = []
        bounds = {}
        for view in (*VIEWS, "three-quarter"):
            image = read_image(folder / "angles" / (view + ".png"))
            box = image.getchannel("A").getbbox()
            if not box or 0 in box[:2] or box[2] == image.width or box[3] == image.height:
                raise ValueError(f"Empty or clipped game view: {view}")
            bounds[view] = box
            if view in VIEWS:
                images.append(image)
        sheet = compose(images, opt.width)
        with (folder / "game.png").open("xb") as stream:
            sheet.save(stream, "PNG")
        preview = Image.new("RGB", sheet.size, "#e8e8e8")
        preview.paste(sheet, mask=sheet.getchannel("A"))
        with (folder / "preview.png").open("xb") as stream:
            preview.save(stream, "PNG")
        report["bounds"] = bounds
        report["outputs"] = {"blend": "game.blend", "sheet": "game.png", "preview": "preview.png",
                             "perspective": "angles/three-quarter.png"}
        (folder / "study.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        if target.exists() or target.is_symlink():
            raise FileExistsError("Choose a new render directory")
        folder.rename(target)
    print(json.dumps({"directory": str(target), **report["outputs"], "warnings": report["warnings"]}))


def inspection_command(opt, output):
    helper = Path(__file__).resolve().with_name("blender_study.py")
    command = [opt.blender, "-b", "--factory-startup", "--disable-autoexec",
               "--python-exit-code", "1", "-P", str(helper), "--",
               str(opt.source.resolve(strict=True)), str(output.resolve()),
               f"--front={opt.front}"]
    for key in ("include", "exclude"):
        for pattern in getattr(opt, key):
            command.append(f"--{key}={pattern}")
    return command


def audit_model(opt):
    if __package__:
        from .audit_review import finish
    else:
        from audit_review import finish
    if opt.sheet and not opt.targets:
        raise ValueError("A design overlay needs --targets for the common projection")
    out = opt.output.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent, prefix=".audit-") as root:
        folder = Path(root) / "measurements"
        command = [*inspection_command(opt, folder), "--audit"]
        for key in ("checks", "targets"):
            path = getattr(opt, key)
            if path:
                command.extend(["--" + key, str(path.resolve(strict=True))])
        subprocess.run(command, check=True)
        summary = finish(folder, opt.reference, opt.sheet, opt.targets)
        if out.exists() or out.is_symlink():
            raise FileExistsError(f"Choose a new output directory: {out}")
        folder.rename(out)
    print(json.dumps(summary))
    if opt.fail_on_conflict and (summary["conflicts"] or summary["pose_conflicts"]):
        sys.exit(2)


def run_study(opt, output, job=None):
    command = inspection_command(opt, output)
    command.extend(["--width", str(opt.width), "--samples", str(opt.samples), f"--shading={opt.shading}"])
    command.extend(f"--material={pattern}" for pattern in opt.material)
    if opt.inspect_only:
        command.append("--inspect-only")
    if job:
        command.extend(["--game-job", str(job), "--game-light", opt.game_light or "formation",
                        "--outline-width", str(1 if opt.outline_width is None else opt.outline_width)])
    with TemporaryDirectory(prefix="figure-maps-") as scratch:
        command.extend(prepare_maps(opt, scratch))
        if job:
            proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  encoding="utf-8", errors="replace")
            if proc.returncode:
                raise ValueError("Game render failed. " + proc.stdout[-2200:])
            return
        subprocess.run(command, check=True)
    report = json.loads((opt.output / "study.json").read_text(encoding="utf-8"))
    if opt.inspect_only:
        print(json.dumps({"visible_meshes": report["selected"], "front": report["front"],
                          "totals": report["totals"], "landmarks": report["landmark_status"]}))
        return
    groups = {kind: [read_image(opt.output / kind / f"{name}.png") for name in VIEWS]
              for kind in ("flat", "shaded")}
    checks = {}
    for name, flat, shaded in zip(VIEWS, groups["flat"], groups["shaded"]):
        checks[name] = {"matched_alpha_bounds": validate_pair(flat, shaded)}
    for kind, images in groups.items():
        sheet = compose(images, opt.width)
        with (opt.output / f"{kind}.png").open("xb") as f:
            sheet.save(f, format="PNG")
        if kind == "shaded":
            preview = Image.new("RGB", sheet.size, "#e8e8e8")
            preview.paste(sheet, (0, 0), sheet.getchannel("A"))
            with (opt.output / "preview.png").open("xb") as f:
                preview.save(f, format="PNG")
    with (opt.output / "alignment.json").open("x", encoding="utf-8") as f:
        json.dump(checks, f, indent=2)
    print("Saved both sheets. Check the camera orientation and materials visually.")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    scan = commands.add_parser("inventory", help="List model and image files as JSON")
    scan.add_argument("folder", type=Path)
    scan.add_argument("output", type=Path)
    study = commands.add_parser("study", help="Inspect or render a Blender or FBX model")
    audit = commands.add_parser("audit", help="Measure parts, joins, proportions and fixed-scale views")
    for step in (study, audit):
        step.add_argument("source", type=Path)
        step.add_argument("output", type=Path, help="New directory for results")
        step.add_argument("--blender", default="blender", help="Path to the Blender executable")
        step.add_argument("--include", action="append", default=[], help="Mesh name or glob. Repeatable")
        step.add_argument("--exclude", action="append", default=[], help="Mesh name or glob. Repeatable")
        step.add_argument("--front", choices=["auto", "+X", "-X", "+Y", "-Y"], default="auto")
    audit.add_argument("--checks", type=Path, help="Private JSON with part selectors and checks")
    audit.add_argument("--targets", type=Path, help="Project turnaround targets.json for landmark comparisons")
    audit.add_argument("--sheet", type=Path, help="Overlay three full views on the aligned project sheet")
    audit.add_argument("--reference", type=Path, help="Earlier audit directory with matching view names")
    audit.add_argument("--fail-on-conflict", action="store_true",
                       help="Keep the evidence and exit 2 for a conflicting join or pose")
    study.add_argument("--inspect-only", action="store_true", help="Measure without rendering")
    study.add_argument("--width", type=int, default=3072)
    study.add_argument("--samples", type=int, default=16)
    study.add_argument("--shading", choices=("figure", "simple", "game"), default="figure",
                       help="Use the figure, simple or game material treatment")
    study.add_argument("--game-inputs", type=Path, help="Game material table, default shader-inputs.json")
    study.add_argument("--game-light", choices=LIGHTS, help="Game lighting profile, default formation")
    study.add_argument("--outline-width", type=float, help="Game outline scale from 0 to 6, default 1")
    study.add_argument("--material", action="append", default=[], metavar="PATTERN=ROLE",
                       help="Override a figure material role, e.g. '*Fringe*=hair'. Repeatable")
    study.add_argument("--hair-mask", type=Path, help="Optional hair edge mask in the green channel")
    study.add_argument("--hair-spec", type=Path, help="Optional hair highlight mask in alpha")
    study.add_argument("--body-mask", type=Path, help="Optional shared body material classes in alpha")
    study.add_argument("--no-auto-maps", action="store_true", help="Skip automatic atlas discovery")
    split = commands.add_parser("split", help="Crop front, anatomical left, and back as PNGs")
    split.add_argument("sheet", type=Path)
    split.add_argument("output", type=Path, help="New directory for views and layout.json")
    group = split.add_mutually_exclusive_group()
    group.add_argument("--cuts", type=int, nargs=2, metavar=("X1", "X2"))
    group.add_argument("--equal", action="store_true", help="Use known equal thirds")
    split.add_argument("--tolerance", type=int, default=20, help="Background tolerance in 8-bit values")
    pack = commands.add_parser("pack", help="Assemble a 16:9 sheet at a shared scale")
    for view in VIEWS:
        pack.add_argument(view, type=Path)
    pack.add_argument("output", type=Path)
    pack.add_argument("--width", type=int, default=3072)
    pack.add_argument("--background", default="transparent", help="Transparent or a color such as #ffffff")
    opt = parser.parse_args(args)
    out = opt.output
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Choose a new output path. Already exists: {out}")
    if opt.action == "study":
        study_model(opt)
    elif opt.action == "audit":
        audit_model(opt)
    elif opt.action == "inventory":
        data = inventory(opt.folder)
        if out.suffix.lower() != ".json":
            raise ValueError("Inventory output must end in .json")
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"Indexed {len(data['files'])} files")
    elif opt.action == "split":
        sheet = read_image(opt.sheet)
        cuts = opt.cuts
        if opt.equal:
            if sheet.width % 3:
                raise ValueError("Equal thirds require a width divisible by three")
            cuts = [sheet.width // 3, sheet.width * 2 // 3]
        if cuts is None:
            cuts = detect_gutters(sheet, opt.tolerance)
        views = split_views(sheet, cuts)
        out.mkdir(parents=True, exist_ok=False)
        for name, im in zip(VIEWS, views):
            im.save(out / f"{name}.png")
        layout = {"size": sheet.size, "cuts": cuts, "order": VIEWS}
        (out / "layout.json").write_text(json.dumps(layout, indent=2), encoding="utf-8")
        print(json.dumps(layout))
    else:
        if out.suffix.lower() != ".png":
            raise ValueError("Sheet output must end in .png")
        images = [read_image(getattr(opt, v)) for v in VIEWS]
        sheet = compose(images, opt.width, opt.background)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as f:
            sheet.save(f, format="PNG")
        print(f"Saved {sheet.width} x {sheet.height} sheet")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Error: {exc}")
