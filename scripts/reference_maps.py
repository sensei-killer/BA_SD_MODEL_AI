"""Build conservative static display maps while preserving every decoded source PNG."""

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageStat


def opaque_glow_map(image, values):
    """Only ignore packed alpha for an explicitly opaque glow material."""
    opaque = {"_Surface": 0, "_AlphaClip": 0, "_SrcBlend": 1, "_DstBlend": 0}
    if (values.get("_GlowStrength", 0) > 0 and all(values.get(k) == v for k, v in opaque.items())
            and "A" in image.getbands() and image.getchannel("A").getextrema()[0] < 255):
        # A few FBX importers read RGB brightness as opacity on a 24-bit image.
        result = image.convert("RGBA")
        result.putalpha(255)
        return result


def mouth_patch(part, triangles, limit):
    """Disallow any other triangle that could sample the replacement rectangle."""
    uv = part["uv"].get("UV0")
    if not uv:
        return None
    patch = []
    for tri in triangles:
        us, vs = zip(*(uv[i][:2] for i in tri))
        if min(us) < 0 or min(vs) < 0 or max(us) > 1 or max(vs) > 1:
            return None
        if min(us) >= limit[0] or min(vs) >= limit[1]:
            continue
        if max(us) >= limit[0] or max(vs) >= limit[1]:
            return None
        patch.append(tri)
    return patch


def same_space(a, b):
    if a is b:
        return True
    left, right = a.get("transform"), b.get("transform")
    return (left and right and len(left) == len(right)
            and all(math.dist(x, y) <= 1e-6 for p, q in zip(left, right) for x, y in zip(p, q)))


def face_color(part, patch, skin, surface, face_triangles):
    """Require consistent skin samples on a nearby face in the same coordinate space."""
    if not same_space(part, surface) or not surface["uv"].get("UV0"):
        return None
    uv, points = surface["uv"]["UV0"], surface["vertices"]
    mouth = {v for tri in patch for v in tri}
    face = {v for tri in face_triangles for v in tri}
    if not mouth or not face or len(mouth) * len(face) > 200000:
        return None
    span = max(max(axis) - min(axis) for axis in zip(*(points[i][:3] for i in face)))
    colors = set()
    for v in mouth:
        distance, i = min((math.dist(part["vertices"][v][:3], points[f][:3]), f) for f in face)
        u, t = uv[i][:2]
        if distance > 0.01 * span or not (0 <= u < 1 and 0 < t <= 1):
            return None
        colors.add(skin.getpixel((int(u * skin.width), int((1 - t) * skin.height))))
    if len(colors) == 1:
        return colors.pop()


def blank_patch(image, part, patch, color):
    """Test only covered texels. Ignore unused corners, but preserve painted expressions."""
    uv = part["uv"]["UV0"]
    mask = Image.new("L", image.size)
    draw = ImageDraw.Draw(mask)
    for tri in patch:
        draw.polygon([(uv[i][0] * image.width, (1 - uv[i][1]) * image.height) for i in tri], fill=255)
    stats = ImageStat.Stat(image.convert("RGBA"), mask)
    if stats.count[0] < 4 or stats.extrema[3] != (255, 255):
        return False
    return (all(lo >= 250 for lo, _ in stats.extrema[:3]) or
            all(hi - lo <= 6 and max(abs(lo - c), abs(hi - c)) <= 20
                for (lo, hi), c in zip(stats.extrema[:3], color)))


def expression_map(stage, bindings, image, values):
    """Read the selected atlas tile only for a blank, unambiguous lower-left mouth patch."""
    part, index = bindings[0]
    mat = part["materials"][index]
    slot = mat["slots"]["_MouthTileTex"]
    cols, rows = (values.get(k, 0) for k in ("_MouthTileCols", "_MouthTileRows"))
    if (not part["uv"].get("UV0") or mat["scale"] != [1, 1] or mat["offset"] != [0, 0]
            or not (1 <= cols <= 256 and 1 <= rows <= 256 and cols == int(cols) and rows == int(rows))):
        return None
    faces = [(p, info, tris) for p, _ in bindings for info, tris in zip(p["materials"], p["triangles"])
             if info and info["original"].casefold().endswith("_face") and info["maps"].get("base")
             and info["scale"] == [1, 1] and info["offset"] == [0, 0]]
    if len(faces) != 1:
        return None
    sx, sy = slot["scale"]
    u, v = slot["offset"]
    if not (0 < sx <= 1 and 0 < sy <= 1 and 0 <= u < 1 and 0 <= v < 1):
        return None
    limit = (1 / (cols * sx), 1 / (rows * sy))
    if max(limit) > 0.5 or not all(math.isclose(a, round(a)) for a in (cols * u, rows * v)):
        return None
    w, h = round(image.width * limit[0]), round(image.height * limit[1])
    if min(w, h) < 4:
        return None
    patches = []
    for owner, slot_index in bindings:
        patch = mouth_patch(owner, owner["triangles"][slot_index], limit)
        if patch is None:
            return None
        if patch:
            patches.append((owner, patch))
    if len(patches) != 1:
        return None
    part, patch = patches[0]
    surface, face, tris = faces[0]
    with Image.open(stage / face["maps"]["base"]) as skin:
        color = face_color(part, patch, skin.convert("RGBA"), surface, tris)
    if not color or color[3] != 255 or not blank_patch(image, part, patch, color):
        return None
    with Image.open(stage / slot["file"]) as atlas:
        if atlas.width % int(cols) or atlas.height % int(rows) or "A" not in atlas.getbands():
            return None
        tw, th = atlas.width // int(cols), atlas.height // int(rows)
        left, bottom = round(atlas.width * u), round(atlas.height * (1 - v))
        tile = atlas.crop((left, bottom - th, left + tw, bottom)).convert("RGBA")
    if tile.getchannel("A").getextrema() != (0, 255):
        return None
    size = round(tw / limit[0]), round(th / limit[1])
    if size[0] < image.width or size[1] < image.height or max(size) > 4096:
        return None
    output = image.convert("RGBA").resize(size, Image.Resampling.BILINEAR)
    patch = Image.alpha_composite(Image.new("RGBA", tile.size, color), tile)
    output.paste(patch, (0, output.height - th))
    return output, {"kind": "static_mouth", "atlas": slot["file"], "face": face["maps"]["base"],
                    "tile": [left, bottom - th, left + tw, bottom], "skin_rgba": list(color)}


def prepare_previews(stage, data, settings, warnings):
    """Attach derived maps to the display material. Keep the source slots intact."""
    uses = {}
    for part in data["meshes"]:
        for index, mat in enumerate(part["materials"]):
            if mat and mat["maps"].get("base"):
                uses.setdefault(mat["name"], []).append((part, index))
    records = []
    names = {Path(f).name.casefold() for f in data.get("images", [])}
    for name, bindings in uses.items():
        part, index = bindings[0]
        mat = part["materials"][index]
        values = settings.get(name, {})
        mouth = "_MouthTileTex" in mat["slots"]
        source = mat["maps"]["base"]
        with Image.open(stage / source) as image:
            if mouth:
                result = expression_map(stage, bindings, image, values)
                if not result:
                    if min(image.size) >= 16:
                        patch = image.crop((1, image.height * 3 // 4 + 1, image.width // 4 - 1,
                                            image.height - 1))
                        if all(low >= 250 for low, _ in patch.convert("RGBA").getextrema()):
                            warnings.append(f"{name}: blank mouth region. Check atlas alignment and face UVs")
                    continue
                display, record = result
            else:
                display = opaque_glow_map(image, values)
                if display is None:
                    if ("A" in image.getbands() and image.getchannel("A").getextrema()[1] == 0):
                        warnings.append(f"{name}: fully transparent base map. Check its alpha channel")
                    continue
                record = {"kind": "opaque_rgb"}
        stem = Path(source).stem
        filename = f"{stem}_preview.png"
        n = 1
        while filename.casefold() in names:
            n += 1
            filename = f"{stem}_preview_{n}.png"
        names.add(filename.casefold())
        file = f"textures/Preview/{filename}"
        (stage / file).parent.mkdir(parents=True, exist_ok=True)
        with (stage / file).open("xb") as stream:
            display.save(stream, format="PNG")
        mat["maps"].update(base=file, source_base=source)
        data["images"].append(file)
        records.append(dict(record, file=file, source=source, material=name, size=list(display.size)))
    return records
