"""Prepare a scale guide, write measured prompts, or check a generated sheet."""

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

VIEWS = ("front", "left", "back")
AXES = {"+X": (1, 0), "-X": (-1, 0), "+Y": (0, 1), "-Y": (0, -1)}
LEVELS = ("crown", "eyes", "chin", "shoulder", "elbow", "wrist", "fingertips",
          "hip", "knee", "ankle", "sole")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def point(xyz):
    return isinstance(xyz, (list, tuple)) and len(xyz) == 3 and all(map(number, xyz))


def validate(target):
    m = target["landmarks"]
    h = m["heights"]
    if not point(m["origin"]) or target["front"] not in AXES:
        raise ValueError("Check the world origin and camera direction")
    if (not isinstance(h, dict) or set(h) - set(LEVELS[:-1])
            or not {"crown", "eyes", "chin", "fingertips"} <= h.keys()
            or not all(map(number, h.values())) or not 0 < h["chin"] < h["eyes"] < h["crown"]
            or not all(0 < z <= h["crown"] for z in h.values())
            or not number(m["span"]) or m["span"] <= 0):
        raise ValueError("Check the crown, eyes, chin, fingertips, span and any other heights")
    if not isinstance(m.get("joints", {}), dict):
        raise ValueError("Expected paired world coordinates in joints")
    for name, pair in m.get("joints", {}).items():
        if name not in h or len(pair) != 2 or not all(map(point, pair)):
            raise ValueError(f"Check the left and right joint coordinates for {name}")
    if not (number(target["height"]) and number(target["sole"])
            and 0 < target["height"] < target["sole"] < 1):
        raise ValueError("Use 0 < height < sole < 1 for the sheet layout")


def screen_x(a, b, front, view):
    """Horizontal displacement in the orthographic cameras used by blender_study."""
    x, y = AXES[front]
    dx, dy = {"front": (-y, x), "left": (-x, -y), "back": (y, -x)}[view]
    return (a[0] - b[0]) * dx + (a[1] - b[1]) * dy


def frame(sheet, camera, target, width):
    """Project the same body axis in each panel. Use a single pixels-per-unit scale."""
    if width < 480 or width % 48:
        raise ValueError("Width must be a multiple of 48, at least 480")
    if sheet.width * 9 != sheet.height * 16 or sheet.width % 3 or "A" not in sheet.getbands():
        raise ValueError("Expected a transparent, equal-column 16:9 study sheet")
    if not point(camera["center"]) or not number(camera["ortho_scale"]) or camera["ortho_scale"] <= 0:
        raise ValueError("Invalid study camera")
    w, h = width // 3, width * 9 // 16
    iw, ih = sheet.width // 3, sheet.height
    source_scale = ih / camera["ortho_scale"]
    m = target["landmarks"]
    scale = h * target["height"] / m["heights"]["crown"]
    ratio = scale / source_scale
    origin, center = m["origin"], camera["center"]
    floor = ih / 2 + (center[2] - origin[2]) * source_scale
    result = Image.new("RGB", (width, h), "white")
    for i, view in enumerate(VIEWS):
        tile = sheet.crop((i * iw, 0, (i + 1) * iw, ih))
        box = tile.getchannel("A").getbbox()
        if not box or min(box[0], box[1], iw - box[2], ih - box[3]) < 1:
            raise ValueError(f"Empty or clipped source in {view}. Check the study")
        axis = iw / 2 + screen_x(origin, center, target["front"], view) * source_scale
        x, y = w / 2 - axis * ratio, h * target["sole"] - floor * ratio
        if min(x + box[0]*ratio, y + box[1]*ratio, w - x - box[2]*ratio,
               h - y - box[3]*ratio) < 2:
            raise ValueError(f"Clipping in {view}. Reduce --height or adjust --sole for all views")
        # Work on white to avoid dark fringes from transparent texels.
        flat = Image.new("RGB", tile.size, "white")
        flat.paste(tile, mask=tile.getchannel("A"))
        # A near-integer translation can introduce a one-level fringe during resampling.
        transform = (1/ratio, 0, round(-x/ratio, 10), 0, 1/ratio, round(-y/ratio, 10))
        image = flat.transform((w, h), Image.Transform.AFFINE, transform,
                               resample=Image.Resampling.BICUBIC, fillcolor="white")
        result.paste(image, (i * w, 0))
    return result


def prompt(target, *, reference=True):
    m = target["landmarks"]
    h = m["heights"]
    c = h["crown"]
    values = ", ".join(f"{key} {h[key]/c:.0%}" for key in ("eyes", "chin", "shoulder", "fingertips", "knee")
                       if key in h)
    source = "Match Image 2 in all three views. " if reference else ""
    return (f"{source}Place the main crown {target['sole']-target['height']:.1%} "
            f"down the canvas and the soles {target['sole']:.1%} down. Keep about "
            f"{c/(c-h['chin']):.2f} heads from soles to main crown, excluding ornaments. "
            f"Measure upward from the soles as a fraction of that height. Aim for {values}. "
            f"Front and back fingertip span is {m['span']/c:.0%} of that height. "
            "Preserve the shoulder width, arm slope, leg thickness and side profile of the stance.\n")


def prompts(targets, out, *, brief=None):
    """Fill only public template fields, leaving paths and measurement metadata private."""
    target = read(targets)
    validate(target)
    fields = {"identity": "", "outfit": "", "exclude": "", "repair": "", "material": ""}
    notes = read(brief) if brief else {}
    if not isinstance(notes, dict) or notes.keys() - fields.keys():
        raise ValueError("Expected a JSON object with optional fields " + ", ".join(fields))
    for key, value in notes.items():
        if not isinstance(value, str):
            raise ValueError(f"Expected text in {key}")
        fields[key] = " ".join(value.split())
    fields["scale"] = prompt(target, reference=False).strip()
    fields["details"] = " ".join(filter(None, (fields["identity"], fields["outfit"], fields["exclude"])))
    fields["frame"] = (f"Keep the main crown {target['sole']-target['height']:.1%} down the canvas "
                       f"and the soles {target['sole']:.1%} down.")
    templates = Path(__file__).resolve().parents[1] / "templates" / "turnarounds"
    rendered = {}
    for name in ("flat", "repair", "shaded", "shaded-reference"):
        text = (templates / f"{name}.txt").read_text(encoding="utf-8").format_map(fields)
        rendered[name] = "\n\n".join(line.strip() for line in text.splitlines() if line.strip()) + "\n"
    out.mkdir(parents=True, exist_ok=False)
    for name, text in rendered.items():
        (out / f"{name}.txt").write_text(text, encoding="utf-8")


def grid(target, height):
    m = target["landmarks"]
    floor = height * target["sole"]
    scale = height * target["height"] / m["heights"]["crown"]
    rows = {name: floor - z * scale for name, z in m["heights"].items()}
    return {**rows, "sole": floor}, m["span"] * scale


def compare(target, size, observed):
    """Positive drift means higher or wider. Never fit a separate scale per view."""
    w, h = size
    if abs(9 * w - 16 * h) > 9:
        raise ValueError("Expected a 16:9 sheet. Inspect borders and panel layout before checking")
    if not isinstance(observed, dict) or set(observed) - set(VIEWS):
        raise ValueError("Use front, left and back as view names")
    rows, span = grid(target, h)
    unit = rows["sole"] - rows["crown"]
    ratios = {key: (rows["sole"] - y) / unit for key, y in rows.items()}
    ratios["span"] = span / unit
    report = {"size_px": size, "target_y_px": rows, "target_span_px": span,
              "target_body_pct": {key: round(100 * r, 3) for key, r in ratios.items()},
              "units": "Drift uses the fixed canvas in percent of target height. "
                       "Proportion differences use each observed sole-to-crown height "
                       "in percentage points. Positive means higher or wider.",
              "views": {}}
    for view in VIEWS:
        expected = dict(rows)
        if view != "left":
            expected["span"] = span
        marks = observed.get(view, {})
        if not isinstance(marks, dict) or marks.keys() - expected.keys():
            raise ValueError(f"Unknown or inapplicable measurement in {view}")
        drift = {}
        for name, actual in marks.items():
            width = name == "span"
            if not number(actual) or not (0 < actual <= math.ceil(w / 3) if width else 0 <= actual < h):
                raise ValueError(f"Out-of-range {name} in {view}")
            delta = actual - expected[name] if width else expected[name] - actual
            drift[name] = round(100 * delta / unit, 3)
        info = {"observed_px": marks, "drift_pct_height": drift,
                "unverified": [k for k in expected if k not in marks]}
        order = [marks[k] for k in ("crown", "eyes", "chin", "sole") if k in marks]
        if any(a >= b for a, b in zip(order, order[1:])):
            raise ValueError(f"Check vertical landmark order in {view}")
        if {"sole", "crown"} <= marks.keys():
            # Separate framing from anatomy without moving a pixel in the overlay.
            height = marks["sole"] - marks["crown"]
            info["height_drift_pct"] = round(100 * (height / unit - 1), 3)
            actual = {key: (value if key == "span" else marks["sole"] - value) / height
                      for key, value in marks.items() if key not in {"crown", "sole"}}
            info["body_pct"] = {key: round(100 * r, 3) for key, r in actual.items()}
            info["proportion_diff_pp"] = {key: round(100 * (r - ratios[key]), 3)
                                          for key, r in actual.items()}
            if "chin" in marks:
                info["heads"] = round(height / (marks["chin"] - marks["crown"]), 3)
        report["views"][view] = info
    measured = sum(len(v["observed_px"]) for v in report["views"].values())
    missing = sum(len(v["unverified"]) for v in report["views"].values())
    report["coverage"] = {
        "mode": "overlay_only" if not measured else "partial" if missing else "measured",
        "observed": measured, "unverified": missing,
    }
    return report


def font(size):
    for name in ("DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow 10.0
        return ImageFont.load_default()


def overlay(image, target, report):
    canvas = image.copy()
    draw = ImageDraw.Draw(canvas, "RGBA")
    w, h = image.size
    rows = report["target_y_px"]
    origin, top = rows["sole"], rows["crown"]
    m = target["landmarks"]
    unit = (origin - top) / m["heights"]["crown"]
    t = max(1, round(h / 800))
    ink, solid, accent = (5, 116, 132, 135), "#006371", "#CC315C"
    text = font(max(9, round(h / 66)))
    for i, view in enumerate(VIEWS):
        cx = w * (i + 0.5) / 3
        draw.line((cx, top, cx, origin), fill=ink, width=t)
        for pair in m.get("joints", {}).values():
            for joint in pair:
                x = cx + screen_x(joint, m["origin"], target["front"], view) * unit
                y = origin - (joint[2] - m["origin"][2]) * unit
                draw.ellipse((x-4*t, y-4*t, x+4*t, y+4*t), fill=solid, outline="white", width=t)
        if view != "left":
            for side in (-1, 1):
                x = cx + side * report["target_span_px"] / 2
                y = rows["fingertips"]
                draw.line((x, y-12*t, x, y+12*t), fill=solid, width=2*t)
        for name, value in report["views"][view]["observed_px"].items():
            if name == "span":
                y = report["views"][view]["observed_px"].get("fingertips", rows["fingertips"])
                for side in (-1, 1):
                    x = cx + side * value / 2
                    draw.line((x, y-10*t, x, y+10*t), fill=accent, width=2*t)
            else:
                draw.line((cx-w/16, value, cx+w/16, value), fill=accent, width=2*t)
    for name, y in rows.items():
        draw.line((0, y, w, y), fill=ink, width=t)
        label = f"{name.capitalize()} {(origin-y)/(origin-top):.0%}"
        draw.text((w * .37, y), label, font=text, anchor="mm", fill=solid,
                  stroke_width=2*t, stroke_fill="white")
    note = "Scale targets and projected joints" if m.get("joints") else "Scale targets"
    draw.text((w/2, h*.035), note, fill=solid, font=text, anchor="mm")
    if any(v["observed_px"] for v in report["views"].values()):
        draw.text((w/2, h*.96), "Pink ticks mark supplied observations", fill=accent,
                  font=text, anchor="mm")
    return canvas


def build(study, out, *, width=3072, height=.75, sole=.90, landmarks=None):
    info = read(study / "study.json")
    marks = read(landmarks) if landmarks else info.get("landmarks")
    if not marks:
        raise ValueError("No compatible landmarks. Supply verified measurements with --landmarks")
    target = {"front": info["front"], "height": height, "sole": sole,
              "reference": info["source"], "landmarks": marks}
    validate(target)
    with Image.open(study / "flat.png") as original:
        sheet = frame(original, info["camera"], target, width)
    review = overlay(sheet, target, compare(target, sheet.size, {}))
    out.mkdir(parents=True, exist_ok=False)
    sheet.save(out / "game-scale.png")
    review.save(out / "overlay.png")
    write(out / "targets.json", target)
    (out / "proportions.txt").write_text(prompt(target), encoding="utf-8")


def check(targets, sheet, out, *, marks=None):
    target = read(targets)
    validate(target)
    with Image.open(sheet) as original:
        source = ImageOps.exif_transpose(original).convert("RGBA")
    image = Image.new("RGB", source.size, "white")
    image.paste(source, mask=source.getchannel("A"))
    report = compare(target, image.size, read(marks) if marks else {})
    review = overlay(image, target, report)
    out.mkdir(parents=True, exist_ok=False)
    review.save(out / "overlay.png")
    write(out / "comparison.json", report)
    return report["coverage"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    steps = parser.add_subparsers(dest="step", required=True)
    guide = steps.add_parser("build", help="Prepare a private scale guide from a Blender study")
    guide.add_argument("study", type=Path)
    guide.add_argument("out", type=Path)
    guide.add_argument("--width", type=int, default=3072)
    guide.add_argument("--height", type=float, default=.75, help="Body height as a fraction of canvas height")
    guide.add_argument("--sole", type=float, default=.90, help="Sole line as a fraction from the top")
    guide.add_argument("--landmarks", type=Path, help="Verified world measurements in study landmark format")
    generate = steps.add_parser("prompts", help="Write four local turnaround prompts from verified targets")
    generate.add_argument("targets", type=Path)
    generate.add_argument("out", type=Path)
    generate.add_argument("--brief", type=Path, help="Optional private JSON with design and editing notes")
    review = steps.add_parser("check", help="Overlay the reference scale on a generated sheet")
    review.add_argument("targets", type=Path)
    review.add_argument("sheet", type=Path)
    review.add_argument("out", type=Path)
    review.add_argument("--marks", type=Path, help="Optional per-view JSON of visible measurements in pixels")
    args = vars(parser.parse_args())
    run = {"build": build, "prompts": prompts, "check": check}[args.pop("step")]
    try:
        result = run(**args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    if run is prompts:
        print("Review the four local prompts and verify the image order before use.")
    elif run is check:
        print(json.dumps(result))
        if not result["observed"]:
            print("Overlay only. No measurements were supplied. Use --marks to measure drift.")
        else:
            print("Inspect the overlay and review any unverified landmarks before accepting the sheet.")
    else:
        print("Inspect overlay.png. Check the crown, footwear, joint positions and any hidden landmarks.")


if __name__ == "__main__":
    main()
