"""Collect the selected draw inputs only. No shader binaries or external survey required."""

import json
import re
from collections import Counter, defaultdict

from . import EXPRESSION, ROLES, slots_for, wants_outline
from .inputs import parameters
from .maps import digest, inspect

if "." in __package__:
    from ..character_source import decode_mesh, object_id
else:
    from character_source import decode_mesh, object_id


def write_json(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


def properties(material, form):
    saved = material.m_SavedProperties
    values = dict(saved.m_Floats or [])
    values.update({key: [c.r, c.g, c.b, c.a] for key, c in (saved.m_Colors or [])})
    fields, textures, defaults = {}, set(), []
    for field in form.m_PropInfo.m_Props:
        k, t = field.m_Name, int(field.m_Type)
        if t == 4:
            textures.add(k)
        elif t in (0, 1, 2, 3):
            if k in values:
                fields[k] = values[k]
            else:
                defaults.append(k)
                data = [getattr(field, f"m_DefValue_{i}_") for i in range(4)]
                fields[k] = data if t in (0, 1) else data[0]
    return fields, textures, defaults


def material_row(reader, material, info, sources, stage, cache):
    shader = reader.dereference(material.m_Shader, "Shader", optional=True)
    parsed = getattr(shader, "m_ParsedForm", None)
    if not parsed or not parsed.m_Name.startswith("MX/"):
        raise ValueError("No matching local character shader definition")
    tag = re.sub(r"[^A-Za-z0-9._-]+", "_", parsed.m_Name.removeprefix("MX/"))
    if tag == EXPRESSION:
        return None
    if tag not in ROLES:
        raise ValueError(f"Unsupported shader {tag}")
    params, used, defaults = properties(material, parsed)
    keys = list(material.m_ValidKeywords or [])
    row = {"name": info["name"], "shader": tag, "source": info["source"],
           "keywords": keys, "rawProperties": params, "defaulted": defaults, "textures": {}}
    parameters(row, True)
    slots = info["slots"]
    required = slots_for(tag)
    if set(slots).intersection(used) != set(required):
        raise ValueError(f"{tag} needs {list(required)}. Found {sorted(set(slots).intersection(used))}")
    for key in required:
        slot = slots[key]
        filename = slot["file"]
        meta, tex = sources[filename]
        if filename not in cache:
            cache[filename] = inspect(stage / filename)
        stats = cache[filename]
        if meta["size"] != stats["size"]:
            raise ValueError(f"{key} dimensions changed")
        sampler = tex.m_TextureSettings
        wrap = [sampler.m_WrapU, sampler.m_WrapV]
        if sampler.m_FilterMode not in (0, 1) or wrap not in ([0, 0], [1, 1]):
            raise ValueError(f"Unsupported sampler for {key}")
        space = "sRGB" if tex.m_ColorSpace == 1 else "Non-Color"
        if key in ("_MaskTex", "_HairSpecTex") and space != "Non-Color":
            raise ValueError(f"Unexpected color space for {key}")
        extra = {}
        if key == "_MaskTex" and ROLES[tag] == "Body":
            extra["layerTexelCounts"] = stats["alphaBands"]
        row["textures"][key] = {
            "file": filename, "source": meta["source"], "uvST": slot["scale"] + slot["offset"],
            "imageSpace": space, "filter": sampler.m_FilterMode, "wrap": wrap,
            "sourceFormat": meta["format"], "mips": max(1, tex.m_MipCount),
            "bindingMatches": True, "uvMatches": True, "sizeMatches": True, **stats, **extra,
        }
    return row


def signatures(mesh):
    fields = [getattr(mesh, key) for key in ("m_Vertices", "m_UV0", "m_Normals", "m_Colors")
              if getattr(mesh, key, None)]
    return [tuple(tuple(x) for x in row) for row in zip(*fields, strict=True)]


def topology(triangles, ids):
    """Preserve submesh boundaries and winding, allowing cyclic triangle rotations."""
    result = []
    for group in triangles:
        counter = Counter()
        for face in group:
            triplet = tuple(ids[i] for i in face)
            counter[min(triplet, triplet[1:] + triplet[:1], triplet[2:] + triplet[:2])] += 1
        result.append(counter)
    return result


def outline_directions(base, outline):
    """Never infer a correspondence from vertex count or position alone."""
    a, b = signatures(base), signatures(outline)
    directions = getattr(outline, "m_Tangents", None)
    if not directions or len(directions) != len(b) or Counter(a) != Counter(b):
        raise ValueError("incompatible outline vertices or missing OL directions")
    triangles, shell = base.get_triangles(), outline.get_triangles()
    if a == b and triangles == shell:
        return [v[:3] for v in directions], "direct"
    if topology(triangles, a) != topology(shell, b):
        raise ValueError("outline submeshes or triangle winding changed")
    by_vertex = {}
    for key, item in zip(b, directions, strict=True):
        direction = tuple(item[:3])
        if by_vertex.setdefault(key, direction) != direction:
            raise ValueError("ambiguous OL directions at a shared vertex")
    return [by_vertex[v] for v in a], "matched"


def root_bind(reader, renderer, part):
    root = getattr(renderer, "m_RootBone", None)
    if root and root.m_PathID:
        target = object_id(reader.dereference(root, "Transform"))
        for index, ptr in enumerate(renderer.m_Bones):
            if object_id(reader.dereference(ptr, "Transform")) == target:
                return part["bind"][index]
    return None


def geometry_records(reader, character, rows, notes):
    """Keep these attributes out of the clean Blender and FBX exports."""
    objects = {f"{cab}:{pid}": obj for (cab, pid), obj in reader.objects.items()}
    library = {m["name"]: m for m in reader.library["meshes"]}
    candidates, result = {}, {}
    for part in character["meshes"]:
        record = library[part["name"]]
        mesh = objects[part["source"]]
        renderer = objects.get(record["renderer"])
        data = {"source": record["source"], "transform": part["transform"],
                "vertices": len(part["vertices"]), "triangles": sum(map(len, part["triangles"]))}
        result[part["name"]] = data
        owned = [rows[m] for m in record["materials"] if m in rows]
        if any(ROLES[m["shader"]] in ("Hair", "Face") for m in owned) and part["bones"]:
            data["rootBind"] = root_bind(reader, renderer, part)
            if not data["rootBind"]:
                notes.append(f"{part['name']}: unknown skinned renderer axes. Check hair and face")
        if not any(wants_outline(row) for row in owned):
            continue
        cab = mesh.assets_file.name.casefold()
        if cab not in candidates:
            candidates[cab] = defaultdict(list)
            for raw in reader.assets[cab].objects.values():
                if raw.type.name == "Mesh":
                    obj = reader.decode(raw)
                    if obj.m_Name.startswith("OL_"):
                        candidates[cab][obj.m_Name[3:]].append(obj)
        paired = candidates[cab][mesh.m_Name]
        try:
            if len(paired) != 1:
                raise ValueError("no unique OL mesh")
            directions, method = outline_directions(decode_mesh(mesh), decode_mesh(paired[0]))
            directions.extend([directions[i] for i in part.get("backface_sources", [])])
            if len(directions) != data["vertices"]:
                raise ValueError("OL direction count changed")
            data.update(directions=directions, correspondence=method)
        except (ValueError, IndexError, AttributeError) as exc:
            notes.append(f"{part['name']}: {exc}. Using normals for the outline")
    return result


def collect(reader, character, stage):
    """Return a reviewable material table. Unrecognized passes retain the display material."""
    rows, excluded, expressions, notes, cache = {}, [], [], [], {}
    sources = {i["file"]: (i, reader.objects[k]) for k, i in reader.images.items()}
    for key, info in reader.materials.items():
        name = info["name"]
        try:
            row = material_row(reader, reader.objects[key], info, sources, stage, cache)
        except (ValueError, KeyError, AttributeError, OSError) as exc:
            notes.append(f"{name}: {exc}. Kept the static display material")
            excluded.append(name)
            continue
        if row is None:
            expressions.append(name)
            excluded.append(name)
        else:
            rows[name] = row
    if not rows:
        reader.warnings.extend(notes)
        reader.warnings.append("No supported game passes. Check the local shader dependencies")
        return None
    geometry = geometry_records(reader, character, rows, notes)
    geom = stage / "shader-geometry.json"
    write_json(geom, geometry)
    table = {
        "version": 1, "manifestHash": digest(stage / "assets.json"),
        "modelHash": digest(stage / (character["key"] + ".blend")),
        "materials": list(rows.values()), "excluded": excluded, "expressions": expressions,
        "geometry": {"file": geom.name, "sha256": digest(geom)}, "notesForReview": notes,
    }
    write_json(stage / "shader-inputs.json", table)
    reader.warnings.extend(notes)
    return {"inputs": "shader-inputs.json", "geometry": geom.name, "materials": len(rows),
            "excluded": excluded, "expressions": expressions}
