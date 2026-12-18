"""Inspect the local paint under one UV coordinate without estimating normals or light."""

import math
from pathlib import Path

from . import ROLES
from .maps import local_file, png
from .values import linear_color, needs_decode


def saturate(value):
    return max(0, min(1, value))


def layer(alpha):
    if alpha in (0.25, 0.5, 0.75):
        return None
    return min(3, int(alpha * 4))


def sample(base, tex, uv):
    """Evaluate the same raw-byte, UV and bilinear rules as the game material graphs."""
    image = png(local_file(base, tex["file"], ".png")).convert("RGBA")
    w, h = image.size
    sx, sy, dx, dy = tex["uvST"]
    u, v = uv[0] * sx + dx, uv[1] * sy + dy
    if not math.isfinite(u) or not math.isfinite(v):
        raise ValueError("Use finite UV coordinates")

    def lookup(x, y):
        if tex["wrap"][0] == 0:
            x, y = x % w, y % h
        else:
            x, y = min(w-1, max(0,x)), min(h-1, max(0,y))
        return image.getpixel((x, h - 1 - y))

    def decode(rgba):
        values = [c / 255 for c in rgba]
        if tex["imageSpace"] == "sRGB":
            return linear_color(values)
        return values

    nearest = lookup(math.floor(u*w), math.floor(v*h))
    sampled = decode(nearest)
    if tex["filter"] == 1:
        px, py = u*w - 0.5, v*h - 0.5
        x, y = math.floor(px), math.floor(py)
        fx, fy = [math.floor(t*256 + 0.5) / 256 for t in (px-x, py-y)]
        def mix(a, b, factor):
            return [s + factor * (t - s) for s, t in zip(a,b)]
        def row(j):
            return mix(decode(lookup(x,j)),decode(lookup(x+1,j)),fx)
        sampled = mix(row(y),row(y+1),fy)
    return {"uv": [u,v], "nearestRGBA8": nearest, "linearRGBA": sampled, "space": tex["imageSpace"]}


def probe(table, name, uv):
    if name not in table["materials"]:
        raise ValueError(f"No supported material named {name}")
    row = table["materials"][name]
    tag = row["shader"]
    kind = ROLES[tag]
    p = row["rawProperties"]
    samples = {slot:sample(Path(table["base"]),info,uv) for slot,info in row["textures"].items()}
    out = {"material":name, "shader":tag, "uv":uv, "samples":samples, "alphaMode":row["mode"]}
    if "_MaskTex" in samples:
        r,g,b,a = samples["_MaskTex"]["linearRGBA"]
        correction = p.get("_Adjustive" + kind + "Shadow",0) if kind in ("Hair","Face") else 0
        paint = r + (g-r)*p.get("_MaskRtoG",0) if kind == "ST" else g
        out["shadowBias"] = (1-2*paint + r*correction) * p.get("_MaskGSensitivity",1)
        if kind == "Body":
            i = layer(a)
            out["layer"] = i
            out["shadowRGB"] = [p["_ShadowTint" + c + "4"][i] for c in "RGB"] if i is not None else [0]*3
            out["threshold"] = p.get("_ShadowThreshold4",[.5]*4)[i] if i is not None else 0
            if i is None:
                out["warning"] = "Exact filtered quarter boundary. No layer is selected"
        if kind in ("General","Body","Hair"):
            out["glowFactor"] = b*p.get("_GlowStrength", 0)
        if "-Inline" in tag:
            out["inlineBeforeLighting"] = r*p.get("_InlineAmount",0)
    if kind not in ("Body","Brow","Halo"):
        default = .4 if kind == "Weapon" else .5
        color = p.get("_ShadowTint")
        out["shadowRGB"] = ((linear_color(color) if needs_decode(kind,"_ShadowTint") else color)[:3]
                            if color else [default]*3)
        out["threshold"] = p.get("_ShadowThreshold",.5)
    if kind == "Hair":
        spec = samples["_HairSpecTex"]["linearRGBA"]
        out["direction"] = [2*c-1 for c in spec[:3]]
        out["highlightGate"] = 1-spec[3]
    if kind == "Weapon":
        r,g,_,_ = samples["_SourceTex"]["linearRGBA"]
        out["highlightBeforeView"] = r
        out["shadowErase"] = saturate(2*g - 1 - out["threshold"])
    opacity = 1
    if row["mode"] == "CUTOUT":
        opacity = int(samples["_MainTex"]["linearRGBA"][3] >= p["_Cutoff"])
    elif row["mode"] == "BLEND":
        opacity = samples.get("_MainTex", {"linearRGBA":[1]*4})["linearRGBA"][3]
        if kind != "Brow" or tag=="C-Eyebrow-OneColor":
            tint_key = "_SimpleBaseColor" if tag=="C-Halo_Simple" else "_Tint"
            opacity *= p.get(tint_key,[1]*4)[3]
        if kind == "ST":
            raw = saturate(b - p.get("_SeeThroughTransparency",0))
            opacity *= saturate(raw/max(1e-8,p.get("_SeeThroughSmoothness",.8)) +
                                p.get("_SeeThroughMinValue",.45))
    out["opacity"] = saturate(opacity)
    return out
