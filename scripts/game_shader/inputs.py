"""Validate texture bindings and normalize both exported and authored shader tables."""

import json
import math

from . import EXPRESSION, ROLES, alpha_mode, slots_for
from .maps import digest, inspect, local_file

VECTORS = {
    "_Tint", "_Color", "_ShadowTint", "_TwoSideTint", "_CodeAddColor", "_CodeAddRimColor",
    "_CodeMultiplyColor", "_OutlineTint", "_OutlineSolidColorTint", "_GlowTint", "_GlowTint0",
    "_GlowMaskColor0", "_SpecColor", "_SimpleBaseColor", "_InlineTint", "_ShadowLightDir",
    "_SpecDirMultiplier", "_FakeLightDir",
}
LAYERED = {
    "_ShadowTintR4", "_ShadowTintG4", "_ShadowTintB4", "_ShadowThreshold4",
    "_RimAreaMultiplier4", "_RimStrength4", "_BaseBrightness4", "_ViewOffset4",
    "_ViewPower4", "_ViewStrength4", "_InvViewPower4", "_InvViewStrength4", "_ViewLightEdge4",
}
SCALARS = {
    "_AdjustiveFaceShadow", "_AdjustiveHairShadow", "_BaseBrightness", "_Cull", "_Cutoff",
    "_DstBlend", "_GlowStrength", "_GlowStrength0", "_GlowStrictness0", "_InlineAmount",
    "_InvViewPower", "_InvViewStrength", "_LightStrong", "_LightValue", "_MaskGSensitivity",
    "_MaskRtoG", "_RimAreaLeveler", "_RimAreaMultiplier", "_RimStrength", "_SeeThroughMinValue",
    "_SeeThroughSmoothness", "_SeeThroughTransparency", "_ShadowStrong", "_ShadowThreshold",
    "_SpecBotArea", "_SpecBotMultiplier", "_SpecStrength", "_SpecStrong", "_SpecTopLeveler",
    "_SpecTopMultiplier", "_SrcBlend", "_ViewLightEdge", "_ViewOffset", "_ViewPower",
    "_ViewStrength", "_ZCorrection", "_ZWrite",
}


def read(path):
    def unique(pairs):
        record = {}
        for key, value in pairs:
            if key in record:
                raise ValueError(f"{path.name}: duplicate field {key}")
            record[key] = value
        return record

    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream, object_pairs_hook=unique)


def number(n):
    return type(n) in (float, int) and math.isfinite(n) and abs(n) <= 3.4e38


def vector(values, size):
    return isinstance(values, list) and len(values) == size and all(map(number, values))


def check_axes(axes):
    if not isinstance(axes, dict) or set(axes) != {"Axis X", "Axis Y", "Axis Z"}:
        raise ValueError("Provide Axis X, Axis Y and Axis Z in Blender object coordinates")
    for key, axis in axes.items():
        if not vector(axis, 3) or abs(math.hypot(*axis) - 1) > 0.001:
            raise ValueError(f"{key} must have unit length")
    for key, a in axes.items():
        for other, b in axes.items():
            if key != other and abs(sum(x * y for x, y in zip(a, b))) > 0.001:
                raise ValueError("The renderer axes must be mutually perpendicular")


def parameters(row, exported):
    props = row.setdefault("rawProperties", {})
    shader = row["shader"]
    kind = ROLES[shader]
    keywords = row.setdefault("keywords", [])
    if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
        raise ValueError("keywords must be a list of strings")
    allowed = set()
    if kind in {"Body", "General", "Simple"}:
        allowed.add("_CHAR_CUTOUT_MODE")
    if shader == "C-Halo_UnlitTextured" or kind == "Weapon":
        allowed.add("_GLOW_0")
    extra = set(keywords) - allowed
    if extra:
        raise ValueError(f"Unsupported shader keywords {sorted(extra)}")
    if not isinstance(props, dict):
        raise ValueError("Expected rawProperties as a JSON object")  # noqa: TRY004
    for key, value in props.items():
        if key in LAYERED and kind != "Body" and not exported:
            raise ValueError(f"{key} requires Layer4")
        if key in VECTORS | LAYERED:
            valid = vector(value, 4)
        elif key in SCALARS:
            valid = number(value)
        elif exported:
            valid = number(value) or vector(value, 4)
        else:
            raise ValueError(f"Unknown property {key}")
        if not valid:
            raise ValueError(f"Invalid parameter shape or number for {key}")
    if props.get("_Cull", 0) not in (0, 1, 2) or props.get("_ZWrite", 1) not in (0, 1):
        raise ValueError("Check _Cull and _ZWrite")
    if ("_SrcBlend" in props or "_DstBlend" in props) and (
            props.get("_SrcBlend"), props.get("_DstBlend")) not in ((1, 0), (5, 10)):
        raise ValueError("Unsupported blend factors")
    if kind == "Body":
        for key in ("_ShadowTintR4", "_ShadowTintG4", "_ShadowTintB4"):
            if key not in props:
                raise ValueError(f"Supply all four values of {key} for Layer4")
    mode = alpha_mode(row)
    if mode == "CUTOUT" and not 0 <= props.get("_Cutoff", -1) <= 1:
        raise ValueError("Cutouts need _Cutoff between 0 and 1")
    if mode == "BLEND" and kind == "Weapon":
        raise ValueError("The weapon pass is opaque")
    for key in ("_MaskRtoG", "_SeeThroughMinValue"):
        if key in props and not 0 <= props[key] <= 1:
            raise ValueError(f"{key} must be between 0 and 1")
    if "axes" in row:
        check_axes(row["axes"])
    for key in ("uv", "vertexColor"):
        if key in row and not isinstance(row[key], str):
            raise ValueError(f"{key} must be a layer name")
    return mode


def image_record(base, slot, info, cache, exported, shader, warnings):
    if isinstance(info, str):
        info = {"file": info}
    if not isinstance(info, dict):
        raise ValueError(f"Invalid texture record for {slot}")  # noqa: TRY004
    if not exported:
        extra = set(info) - {"file", "imageSpace", "filter", "wrap", "uvST", "size", "pngHash", "mips"}
        if extra:
            raise ValueError(f"Unexpected texture settings on {slot}: {sorted(extra)}")
    path = local_file(base, info.get("file"), ".png")
    if path not in cache:
        cache[path] = inspect(path)
    measured = cache[path]
    for key in ("pngHash", "size", "ranges"):
        if (key in info and info[key] != measured[key]) or (exported and key != "ranges" and not info.get(key)):
            raise ValueError(f"{slot} {key} mismatch on {path.name}")
    if any(info.get(k, True) is not True for k in ("bindingMatches", "sizeMatches", "uvMatches")):
        raise ValueError(f"Unverified binding for {slot}")
    info.update(measured)
    info.setdefault("imageSpace", "sRGB" if slot == "_MainTex" else "Non-Color")
    info.setdefault("filter", 1)
    info.setdefault("wrap", [1, 1])
    info.setdefault("mips", 1)
    info.setdefault("uvST", [1, 1, 0, 0])
    if (info["imageSpace"] not in ("sRGB", "Non-Color") or
            (slot in ("_MaskTex", "_HairSpecTex") and info["imageSpace"] != "Non-Color")):
        raise ValueError(f"Invalid color space on {slot}")
    if info["filter"] not in (0, 1) or info["wrap"] not in ([0, 0], [1, 1]):
        raise ValueError(f"Unsupported filter or wrap on {slot}")
    if not vector(info["uvST"], 4) or type(info["mips"]) is not int or info["mips"] < 1:
        raise ValueError(f"Invalid UV transform or mip count on {slot}")
    if info["mips"] != 1:
        warnings.append(f"{path.name}: sampling the exported top level only")
    if slot == "_HairSpecTex" or (slot == "_MaskTex" and ROLES[shader] == "Body"):
        if info["mode"] != "RGBA":
            if not exported:
                raise ValueError(f"{slot} needs a packed alpha channel")
            warnings.append(f"{path.name}: no stored alpha. Using A = 1")
        if slot == "_MaskTex":
            info["layerTexelCounts"] = info["alphaBands"]
        if slot == "_HairSpecTex" and info["ranges"]["A"] == [0, 0]:
            warnings.append(f"{path.name}: all hair thresholds are 1. Check the intended highlight range")
    return info

def load_table(path, source=None):
    """Exported paths follow assets.json. Authored paths follow the table itself."""
    path = path.resolve(strict=True)
    table = read(path)
    if not isinstance(table, dict) or table.get("version") != 1 or not isinstance(table.get("materials"), list):
        raise ValueError("Expected a version 1 shader table with a materials list")
    exported = "manifestHash" in table
    base = source.resolve(strict=True).parent if exported and source else path.parent
    catalog = {}
    if exported:
        if source and table.get("modelHash") and digest(source) != table["modelHash"]:
            raise ValueError("This geometry table belongs to a different Blender file. Use an authored table for edits")
        manifest = local_file(base, "assets.json", ".json")
        if digest(manifest) != table["manifestHash"]:
            raise ValueError("The shader table does not match assets.json")
        assets = read(manifest)
        catalog = {r["name"]: r for r in assets["materials"]}
        texture_ids = {t["file"]: t["source"] for t in assets["textures"]}
        if table.get("warnings"):
            raise ValueError("Resolve the source binding warnings before rendering")
    else:
        extra = set(table) - {"version", "materials", "axes", "excluded"}
        if extra:
            raise ValueError(f"Unknown table fields {sorted(extra)}")
    if "axes" in table:
        check_axes(table["axes"])
    warnings, cache, rows = [], {}, {}
    excluded = table.get("excluded", [])
    if not isinstance(excluded, list) or not all(isinstance(s, str) and s for s in excluded):
        raise ValueError("excluded must list exact material names")
    if len(set(excluded)) != len(excluded):
        raise ValueError("Duplicate exclusion")
    for row in table["materials"]:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"].strip():
            raise ValueError("Every material needs a nonempty name")
        name, tag = row["name"], row.get("shader")
        if name in rows or name in excluded:
            raise ValueError(f"Ambiguous material mapping for {name}")
        if not isinstance(tag, str) or tag not in ROLES:
            raise ValueError(f"{name}: unsupported shader {tag}")
        if exported:
            if name not in catalog or not row.get("source") or catalog[name]["source"] != row["source"]:
                raise ValueError(f"{name}: material binding mismatch")
        else:
            extra = set(row) - {"name", "shader", "textures", "rawProperties", "keywords", "uv", "vertexColor", "axes"}
            if extra:
                raise ValueError(f"{name}: unknown fields {sorted(extra)}")
        try:
            row["mode"] = parameters(row, exported)
            textures = row.setdefault("textures", {})
            required = slots_for(tag)
            if not isinstance(textures, dict) or set(textures) != set(required):
                raise ValueError(f"{tag} expects exactly these texture slots: {list(required)}")
            for slot, raw in textures.items():
                info = image_record(base, slot, raw, cache, exported, tag, warnings)
                if exported:
                    bound = catalog[name]["slots"].get(slot, {})
                    if (bound.get("file") != info["file"] or
                            bound.get("scale", []) + bound.get("offset", []) != info["uvST"] or
                            not info.get("source") or info["source"] != texture_ids.get(info["file"])):
                        raise ValueError(f"{slot}: source, file, or UV binding changed")
                textures[slot] = info
            if row["mode"] == "CUTOUT" and textures["_MainTex"]["mode"] != "RGBA":
                raise ValueError("A cutout requires explicit alpha in _MainTex")
            if "_MaskTex" in textures and textures["_MaskTex"]["ranges"]["G"][0] == 0 and (
                    textures["_MaskTex"]["ranges"]["G"][1] == 0 and ROLES[tag] != "ST"):
                warnings.append(f"{name}: black mask G biases toward light with positive sensitivity")
            rows[name] = row
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
    if not rows:
        raise ValueError("No supported materials in the shader table")
    geometry = None
    if exported and table.get("geometry"):
        entry = table["geometry"]
        geometry = local_file(base, entry["file"], ".json")
        if digest(geometry) != entry["sha256"]:
            raise ValueError("Shader geometry digest mismatch")
    # Earlier research tables listed only the expression material names.
    expressions = table.get("expressions", [])
    if exported and "expressions" not in table:
        expressions = [n for n in excluded if n in catalog and "_MouthTileTex" in catalog[n]["slots"]]
    if not isinstance(expressions, list) or any(n not in excluded for n in expressions):
        raise ValueError(f"Invalid {EXPRESSION} list")
    return {"materials": rows, "excluded": excluded, "expressions": expressions,
            "axes": table.get("axes"), "warnings": list(table.get("notesForReview", [])) + warnings,
            "images": len(cache), "base": str(base), "geometry": str(geometry) if geometry else None,
            "manifestHash": table.get("manifestHash"), "tableHash": digest(path)}


def summary(table):
    return {"tableHash": table["tableHash"], "images": table["images"],
            "materials": [{"name": name, "shader": row["shader"], "alphaMode": row["mode"],
                           "textures": row["textures"]} for name, row in table["materials"].items()],
            "excluded": table["excluded"], "expressions": table["expressions"], "warnings": table["warnings"]}
