"""Finish private model audits with matched inspection plates and coverage summaries."""

import hashlib
import json
import math
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

if __package__:
    from .turnaround import AXES, VIEWS, screen_x, validate
else:
    from turnaround import AXES, VIEWS, screen_x, validate

PALETTE = ("#177584", "#c0561d", "#6b4baf", "#c52c48")
INK = "#193449"
BACKGROUND = "#f1f5f8"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def font(size):
    for name in ("DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def clip(text, size):
    return text if len(text) <= size else text[:size - 3] + "..."


def section_image(cuts, camera):
    n = camera["size"] * 2
    scale = n / camera["span"]
    image = Image.new("RGB", (n, n), BACKGROUND)
    draw = ImageDraw.Draw(image)
    for i in range(1, 10):
        x = i * n / 10
        color = "#bacbd6" if i == 5 else "#dfe8ed"
        draw.line((x, 0, x, n), fill=color, width=2)
        draw.line((0, x, n, x), fill=color, width=2)
    for i, lines in enumerate(cuts):
        for pair in lines:
            segment = [(n / 2 + x * scale, n / 2 - y * scale) for x, y in pair]
            draw.line(segment, fill=PALETTE[i % len(PALETTE)], width=5)
    return image.resize((n // 2, n // 2), Image.Resampling.LANCZOS)


def tile(path, size, warning):
    if warning:
        image = Image.new("RGB", (size, size), BACKGROUND)
        ImageDraw.Draw(image).text((size / 2, size / 2), "Unverified base color", font=font(24),
                                   anchor="mm", fill=INK)
        return image, None
    with Image.open(path) as im:
        rgba = im.convert("RGBA")
    if rgba.size != (size, size):
        raise ValueError("Unexpected review image size")
    a = rgba.getchannel("A")
    image = Image.new("RGB", rgba.size, BACKGROUND)
    image.paste(rgba, mask=a)
    return image, a


def plate(folder, row):
    camera = row["camera"]
    n = camera["size"]
    out = Image.new("RGB", (4 * n + 15, n + 90), "white")
    draw = ImageDraw.Draw(out)
    for i, (title, key) in enumerate([("Unlit preview", "flat"), ("Clay", "clay"),
                                      ("Evaluated triangles", "wire"), ("Section", "section")]):
        x = i * (n + 5)
        draw.text((x + 16, 11), title, font=font(22), fill=INK)
        if key == "section":
            cuts = row.pop("section")
            (folder / "section.json").write_text(
                json.dumps(dict(zip(row["parts"], cuts, strict=True)), allow_nan=False), encoding="utf-8")
            image = section_image(cuts, camera)
            image.save(folder / "section.png")
        else:
            image, alpha = tile(folder / f"{key}.png", n, key == "flat" and row["warnings"])
            if key == "clay":
                box = alpha.getbbox()
                if not box:
                    raise ValueError(f"Empty clay view in {folder.name}. Check camera and part selection")
                row["bounds_px"] = box
                row["touches_frame"] = 0 in box[:2] or n in box[2:]
                if row["touches_frame"] and camera["framing"] == "full":
                    raise ValueError(f"Clipped full view in {folder.name}. Reframe both models at one scale")
        out.paste(image, (x, 44))
    draw.text((16, n + 54), f"Grid  {camera['span'] / 10:.5g} BU", font=font(20), fill=INK)
    x = 300
    for i, part in enumerate(row["parts"]):
        if x > out.width - 440:
            draw.text((x, n + 54), f"+ {len(row['parts']) - i} more", font=font(20), fill=INK)
            break
        label = clip(part, 30)
        draw.text((x, n + 54), label, font=font(20), fill=PALETTE[i % len(PALETTE)])
        x += 45 + draw.textlength(label, font=font(20))
    out.save(folder / "plate.png")


def match(a, b):
    return (a["size"] == b["size"] and a["cull"] == b["cull"] and a["framing"] == b["framing"]
            and all(math.isclose(x, y, abs_tol=1e-7)
                    for x, y in zip(a["center"], b["center"], strict=True))
            and math.isclose(a["span"], b["span"], rel_tol=1e-8)
            and all(math.isclose(x, y, abs_tol=1e-7) for i, j in zip(a["axes"], b["axes"], strict=True)
                    for x, y in zip(i, j, strict=True)))


def compare_views(folder, reference, row, other):
    if not match(row["camera"], other["camera"]):
        raise ValueError("View span, camera axes, culling and image size must match the reference")
    name = other["directory"]
    if not re.fullmatch(r"view-[0-9]{2,}", name):
        raise ValueError("Invalid reference view directory")
    old = reference / name
    n = row["camera"]["size"]
    _, ref = tile(old / "clay.png", n, False)
    _, new = tile(folder / "clay.png", n, False)
    ref, new = (a.point(lambda v: 255 if v >= 128 else 0) for a in (ref, new))
    outside = ImageChops.subtract(new, ref)
    missing = ImageChops.subtract(ref, new)
    overlay = Image.new("RGB", new.size, BACKGROUND)
    overlay.paste("#527080", mask=ref)
    overlay.paste("#07887e", mask=outside)
    overlay.paste("#e78132", mask=missing)
    overlay.save(folder / "silhouette.png")
    with Image.open(old / "plate.png") as a, Image.open(folder / "plate.png") as b:
        if a.size != b.size:
            raise ValueError("Review plates must have matching dimensions")
        result = Image.new("RGB", (a.width, (a.height + 54) * 2), "white")
        draw = ImageDraw.Draw(result)
        for i, (im, label) in enumerate(((a, "Reference"), (b, "Candidate"))):
            y = i * (a.height + 54)
            draw.rectangle((0, y, a.width, y + 50), fill=INK)
            draw.text((16, y + 9), label, font=font(25), fill="white")
            result.paste(im, (0, y + 54))
        result.save(folder / "comparison.png")
    return {"reference_center": other["camera"]["center"],
            "reference_only_pixels": missing.histogram()[255],
            "candidate_only_pixels": outside.histogram()[255],
            "either_touches_frame": row["touches_frame"] or other["touches_frame"]}


def design_overlay(folder, report, sheet, targets):
    """Project clay outlines onto the fixed sheet. Never fit each silhouette separately."""
    target = json.loads(targets.read_text(encoding="utf-8-sig"))
    validate(target)
    if hashlib.sha256(targets.read_bytes()).hexdigest() != report["measurements"]["targets_sha256"]:
        raise ValueError("Targets changed during the audit")
    with Image.open(sheet) as original:
        source = ImageOps.exif_transpose(original).convert("RGBA")
    w, h = source.size
    if abs(w * 9 - h * 16) > 9:
        raise ValueError("The aligned project sheet must be 16:9")
    canvas = Image.new("RGB", source.size, "white")
    canvas.paste(source, mask=source.getchannel("A"))
    marks = target["landmarks"]
    origin = marks["origin"]
    scale = h * target["height"] / marks["heights"]["crown"]
    x, y = AXES[target["front"]]
    directions = ((x, y, 0), (-y, x, 0), (-x, -y, 0))
    meta = {"sheet": sheet.name, "sha256": hashlib.sha256(sheet.read_bytes()).hexdigest(),
            "pixels_per_unit": scale, "clipped_panels": []}
    for i, (name, axis) in enumerate(zip(VIEWS, directions, strict=True)):
        row = report["views"].get(name)
        if not row or row["camera"]["framing"] != "full":
            raise ValueError("A sheet overlay needs full views named front, left and back")
        camera = row["camera"]
        if not all(math.isclose(a, b, abs_tol=1e-7) for a, b in zip(
                camera["axes"][1] + camera["axes"][2], [0, 0, 1, *axis], strict=True)):
            raise ValueError(f"Check the {name} camera against the target orientation")
        center = camera["center"]
        width = round(w * (i + 1) / 3) - round(w * i / 3)
        span = camera["span"] * scale
        cx = width / 2 + screen_x(center, origin, target["front"], name) * scale
        cy = h * target["sole"] - (center[2] - origin[2]) * scale
        f = camera["size"] / span
        with Image.open(folder / row["directory"] / "clay.png") as image:
            mask = image.getchannel("A")
        panel = mask.transform((width, h), Image.Transform.AFFINE,
                               (f, 0, (span / 2 - cx) * f, 0, f, (span / 2 - cy) * f),
                               resample=Image.Resampling.BILINEAR)
        box = panel.getbbox()
        if not box or min(box[0], box[1], width - box[2], h - box[3]) == 0:
            meta["clipped_panels"].append(name)
        radius = 2 * max(1, round(h / 900)) + 1
        edge = ImageChops.subtract(panel.filter(ImageFilter.MaxFilter(radius)),
                                   panel.filter(ImageFilter.MinFilter(radius)))
        canvas.paste("#007d86", (round(w * i / 3), 0, round(w * (i + 1) / 3), h), edge)
    canvas.save(folder / "design-overlay.png")
    return meta


def review_notes(report):
    """Give the agent an editable evidence index. Leave all visual decisions open."""
    def label(value):
        return " ".join(str(value).split()).replace("|", " / ").replace("[", "(").replace("]", ")")

    def number(value):
        return f"{value:.7g}" if value is not None else "unverified"

    source = label(report["source"])
    coverage = report["coverage"]
    lines = [f"# Model review for {source}", "",
             (f"Frame {report['frame']} in Blender {report['blender']}. "
              f"{report['totals']['meshes']} selected meshes and {report['totals']['triangles']} triangles."),
             "", "[Measurements](audit.json) · [Selection](study.json)", "",
             "**Acceptance remains open.** Check the design and reference before revising the model.", ""]
    if "reference" in report:
        lines += [f"Construction reference — {label(report['reference']['source'])}", ""]
    if "design" in report:
        lines += [f"[Design overlay](design-overlay.png) on {label(report['design']['sheet'])}", ""]
    for warning in report["warnings"] + coverage["pose_warnings"]:
        lines.append(f"- {label(warning)}")
    lines += ["", "## Connections", ""]
    if not report["joins"]:
        lines.append("No joins tested. Identify the actual contact regions in the inventory.")
    else:
        lines += ["| Check | Expected | Whole gap (BU) | Root gap (BU) | Cap inside | Matched edges | Finding |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for key, row in report["joins"].items():
            end = row.get("anchor")
            gap = number(end["region"]["gap"]) if end else "-"
            count = "-" if not end else f"{number(end['inside'])} / {len(end['cap_vertices'])}"
            lines.append(f"| {label(key)} | {row['request'].get('expect', 'observe')} | "
                         f"{number(row['surface']['gap'])} | {gap} | {count} | "
                         f"{row['seam']['position_edges']} | {row['status']} |")
    marks = report["measurements"]
    lines += ["", "## Proportions", "", f"Coverage — {marks['coverage']}", ""]
    if marks["unverified"]:
        lines += ["Missing measurements — " + ", ".join(map(label, marks["unverified"])), ""]
    if marks["comparison"]:
        lines += ["| Feature | Target (BU) | Measured (BU) | Difference (BU) |",
                  "| --- | --- | --- | --- |"]
        for key, row in marks["comparison"].items():
            vals = " | ".join(number(row[k]) for k in ("target", "actual", "delta"))
            lines.append(f"| {label(key)} | {vals} |")
    lines += ["", "## Inspection images", ""]
    if not report["views"]:
        lines.append("No views requested. Visual comparisons remain untested.")
    for name, row in report["views"].items():
        path = row["directory"]
        links = f"[Plate]({path}/plate.png)"
        if "comparison" in row:
            links += f" · [Comparison]({path}/comparison.png) · [Silhouette]({path}/silhouette.png)"
        lines.append(f"- [ ] {label(name)} — {links}")
    lines += ["", "## Motion", "", f"Coverage — {coverage['motion']}", ""]
    for pose, data in report["poses"].items():
        for key, item in data["joins"].items():
            lines.append(f"- {label(pose)} / {label(key)} — {item['status']}, "
                         f"peak displacement {number(item['max_vertex_displacement'])} BU, "
                         f"reset error {number(data['reset_error'])} BU")
    lines += ["", "## Agent observations", "",
              ("Record the source construction, the intended adaptation, the observed result and the next check. "
               "Link the corrected view or mark the item untested. Keep intentional differences separate from defects."),
              "", "| Region | Reference and design | Finding | Change and recheck |",
              "| --- | --- | --- | --- |", "| | | | |", ""]
    return "\n".join(lines)


def finish(folder, reference, sheet=None, targets=None):
    path = folder / "audit.json"
    report = read(path)
    other = None
    if reference:
        ref_path = Path(reference) / "audit.json"
        other = read(ref_path)
        if other.get("schema") != report["schema"]:
            raise ValueError("Use a reference audit with the same schema")
        report["reference"] = {"source": other["source"], "sha256": other["sha256"],
                               "report_sha256": hashlib.sha256(ref_path.read_bytes()).hexdigest()}
    for name, row in report["views"].items():
        root = folder / row["directory"]
        plate(root, row)
        if row["warnings"]:
            report["warnings"].append(f"{name}: unlit preview unavailable. Inspect material warnings.")
        if other:
            if name not in other["views"]:
                raise ValueError(f"Missing reference view {name!r}")
            row["comparison"] = compare_views(root, reference, row, other["views"][name])
    if other and not report["views"]:
        raise ValueError("Request matching views when using --reference")
    if sheet:
        report["design"] = design_overlay(folder, report, sheet, targets)
        if report["design"]["clipped_panels"]:
            report["warnings"].append("The projected model reaches the edge of a design panel.")
    report["coverage"]["design_overlay"] = "pending" if sheet else "untested"
    report["coverage"]["reference_views"] = "compared" if other else "untested"
    summary = {**report["coverage"], "measurements": report["measurements"]["coverage"],
               "missing_landmarks": report["measurements"]["unverified"],
               "views": len(report["views"]), "warnings": report["warnings"]}
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (folder / "review.md").write_text(review_notes(report), encoding="utf-8")
    return summary
