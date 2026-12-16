"""Read the selected character's geometry and material pointers from local bundles."""

import json
from pathlib import Path
import re


def read_map(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def select_parts(key, names, body=None):
    """Keep common parts and at most one numbered costume. Never merge alternatives."""
    prefix = re.escape(key) + "_"
    parts = [n for n in names if re.fullmatch(prefix + r"(?:body\d*|head|face|hair|halo)", n, re.I)]
    numbered = sorted(n for n in parts if re.search(r"_body\d+$", n, re.I))
    if not any(re.search(r"_body\d*$", n, re.I) for n in parts):
        raise ValueError(f"No supported body renderer for {key}. Inspect the selected mesh bundle")
    if body:
        selected = [n for n in numbered if n.casefold() == body.casefold()]
        if len(selected) != 1:
            raise ValueError("Choose --body from: " + (", ".join(numbered) or "no numbered bodies"))
    elif len(numbered) > 1:
        raise ValueError("Choose one outfit with --body: " + ", ".join(numbered))
    else:
        selected = numbered
    return [n for n in parts if n not in numbered or n in selected]


def local_transform(t):
    p, q, s = t.m_LocalPosition, t.m_LocalRotation, t.m_LocalScale
    return [(p.x, p.y, p.z), (q.w, q.x, q.y, q.z), (s.x, s.y, s.z)]


def object_id(obj):
    return obj.assets_file.name.casefold(), obj.object_reader.path_id


def skin_weights(indices, weights, vertex_count):
    """A single bone index per vertex carries an implicit weight of one."""
    if not indices or len(indices) != vertex_count:
        raise ValueError("Missing or incomplete bone indices")
    if not weights and all(len(ids) == 1 for ids in indices):
        return [(1.0,)] * vertex_count
    if not weights or len(weights) != vertex_count:
        raise ValueError("Missing or incomplete bone weights")
    return weights


def compressed_skin(indices, weights, vertex_count):
    """Split packed influences in integer units before converting to floats."""
    joints, rows = [], []
    wi = bi = 0
    for vertex in range(vertex_count):
        remaining = 31
        row = []
        # Only the first three weights are explicit. A positive remainder
        # requires one more bone index. Float sums can invent that fourth bone.
        while remaining and len(row) < 3:
            if wi >= len(weights) or not 0 <= weights[wi] <= remaining:
                raise ValueError(f"Invalid compressed weights at vertex {vertex}")
            remaining -= weights[wi]
            row.append(weights[wi])
            wi += 1
        if remaining:
            row.append(remaining)
        end = bi + len(row)
        if end > len(indices):
            raise ValueError(f"Missing compressed bone index at vertex {vertex}")
        joints.append(indices[bi:end])
        rows.append([value / 31 for value in row])
        bi = end
    if wi != len(weights) or bi != len(indices):
        raise ValueError("Extra compressed skin data after the last vertex")
    return joints, rows


def decode_mesh(mesh):
    from UnityPy.helpers.MeshHelper import MeshHandler

    packed = mesh.m_CompressedMesh
    has_skin = packed and packed.m_Weights.m_NumItems
    if has_skin:
        from attrs import evolve
        from UnityPy.helpers.PackedBitVector import unpack_ints

        # Skip UnityPy's floating-point skin decoder on a separate mesh view.
        # Keep the shared source intact, including the reader for streamed data.
        geometry = evolve(packed, m_Weights=evolve(packed.m_Weights, m_NumItems=0))
        source = evolve(mesh, m_CompressedMesh=geometry)
        source.object_reader = mesh.object_reader
    else:
        source = mesh
    data = MeshHandler(source)
    data.process()
    if has_skin:
        data.m_BoneIndices, data.m_BoneWeights = compressed_skin(
            unpack_ints(packed.m_BoneIndices), unpack_ints(packed.m_Weights), len(data.m_Vertices))
    return data


def separate_backfaces(part):
    """Give reversed copies of a triangle separate points so Blender keeps both faces."""
    count = len(part["vertices"])
    seen, copies = set(), {}
    for group in part["triangles"]:
        for index, face in enumerate(group):
            if len(set(face)) != 3 or min(face) < 0 or max(face) >= count:
                raise ValueError(f"Invalid triangle in {part['name']}")
            # Rotate the lowest index to the front without changing winding.
            start = face.index(min(face))
            a, b, c = face[start:] + face[:start]
            if (a, b, c) in seen:
                raise ValueError(f"Repeated triangle with identical winding in {part['name']}")
            if (a, c, b) in seen:
                group[index] = [copies.setdefault(v, count + len(copies)) for v in face]
            seen.add((a, b, c))
    if not copies:
        return
    for fields in (part, part["uv"]):
        keys = ("vertices", "normals", "colors", "indices", "weights") if fields is part else fields
        for key in keys:
            values = fields.get(key)
            if values:
                if len(values) != count:
                    raise ValueError(f"Incomplete {key} on {part['name']}")
                fields[key] = [*values, *(values[v] for v in copies)]
    part["backface_sources"] = list(copies)


class CharacterSource:
    def __init__(self, index, rows, root, preload, source_path):
        self.rows, self.root, self.preload = rows, root, preload
        self.source_path = source_path
        self.used, self.warnings = [], []
        self.textures, self.bones, self.bone_ids = {}, {}, {}
        self.assets, self.objects, self.owners, self.loaded = {}, {}, {}, {}
        for name, cabs in read_map(index / "bundle_files.json").items():
            for cab in cabs:
                self.add_owner(cab, root, name)
        shared = index / "preload_cab_map.json"
        if shared.is_file():
            for cab, name in read_map(shared).items():
                self.add_owner(cab, preload, name)

    def add_owner(self, cab, folder, name):
        locations = self.owners.setdefault(cab.casefold(), [])
        if (folder, name) not in locations:
            locations.append((folder, name))

    def load(self, folder, name):
        try:
            import UnityPy
        except ImportError as exc:
            raise ImportError("Install UnityPy for --files or --out. Plain lookup needs only Python") from exc
        size = self.rows.get(name, {}).get("size") if folder == self.root else None
        path = self.source_path(folder, name, size)
        if path in self.loaded:
            return self.loaded[path]
        env = UnityPy.load(path.read_bytes())
        files = [f for f in env.cabs.values() if hasattr(f, "objects")]
        if not files:
            raise ValueError(f"No serialized assets in {name}")
        for asset in files:
            key = asset.name.casefold()
            if key in self.assets:
                raise ValueError(f"Duplicate serialized file: {key}")
            self.assets[key] = asset
        self.used.append(path)
        self.loaded[path] = files
        return files

    def record(self, ptr, expected=None, optional=False):
        """Resolve a path ID only inside its owning serialized file."""
        if not ptr.m_PathID:
            raise ValueError(f"Null {expected or 'asset'} reference")
        asset = ptr.assetsfile
        if ptr.m_FileID:
            if not 1 <= ptr.m_FileID <= len(asset.externals):
                raise ValueError(f"Invalid external file ID for {expected}")
            cab = asset.externals[ptr.m_FileID - 1].name.casefold()
            locations = self.owners.get(cab, [])
            if len(locations) > 1:
                raise ValueError(f"Ambiguous bundle owner for {cab}")
            if cab not in self.assets:
                if not locations or locations[0][0] is None:
                    if optional:
                        return None
                    raise ValueError(f"No bundle for {cab}. Check the CAB maps and shared folder")
                self.load(*locations[0])
            if cab not in self.assets:
                raise ValueError(f"Indexed bundle does not contain {cab}. Refresh the CAB map")
            asset = self.assets[cab]
        record = asset.objects.get(ptr.m_PathID)
        if record is None or (expected and record.type.name != expected):
            raise ValueError(f"Missing {expected or 'asset'} {ptr.m_PathID} in {asset.name}. Check the index")
        return record

    def decode(self, record):
        ident = (record.assets_file.name.casefold(), record.path_id)
        if ident not in self.objects:
            self.objects[ident] = record.read()
        return self.objects[ident]

    def dereference(self, ptr, expected, optional=False):
        record = self.record(ptr, expected, optional)
        if record is None:
            return None
        return self.decode(record)

    def component(self, obj, kind):
        for c in obj.m_Component:
            ptr = c.component
            if ptr.m_FileID == 0:
                record = ptr.assetsfile.objects.get(ptr.m_PathID)
                if record and record.type.name == kind:
                    return self.dereference(ptr, kind)
        raise ValueError(f"No {kind} on {obj.m_Name}")

    def lineage(self, transform):
        chain, seen = [], set()
        while transform is not None:
            ident = object_id(transform)
            if ident in seen:
                raise ValueError("Transform cycle in source hierarchy")
            seen.add(ident)
            chain.append(transform)
            parent = transform.m_Father
            transform = self.dereference(parent, "Transform") if parent.m_PathID else None
        return chain[::-1]

    def bone_name(self, name, transform):
        if self.bone_ids.setdefault(name, object_id(transform)) != object_id(transform):
            raise ValueError(f"Ambiguous bone name: {name}")
        return name

    def bone(self, ptr):
        chain = self.lineage(self.dereference(ptr, "Transform"))
        parent, transforms = None, []
        for t in chain:
            transforms.append(local_transform(t))
            name = self.dereference(t.m_GameObject, "GameObject").m_Name
            if t is chain[0] and len(chain) > 1 and name.casefold() == self.key + "_mesh":
                continue
            name = self.bone_name(name, t)
            self.bones.setdefault(name, {"parent": parent, "transform": transforms.copy()})
            parent = name
        return parent

    def texture(self, obj, *, allow_duplicates=False):
        stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", obj.m_Name).strip(" .")
        if not stem or re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", stem, re.I):
            raise ValueError("Unsupported texture name")
        if stem.casefold().startswith(self.key + "_"):
            stem = self.key + stem[len(self.key):]
        name = stem + ".png"
        taken = set()
        for existing, tex in self.textures.items():
            if object_id(tex) == object_id(obj):
                return existing
            taken.add(existing.casefold())
        if name.casefold() in taken and not allow_duplicates:
            raise ValueError(f"Conflicting texture filenames: {name}")
        suffix = 1
        while name.casefold() in taken:
            suffix += 1
            name = f"{stem}_{suffix}.png"
        self.textures[name] = obj
        return name

    def material(self, ptr):
        mat = self.dereference(ptr, "Material")
        sources = {k: env for k, env in mat.m_SavedProperties.m_TexEnvs if env.m_Texture.m_PathID}
        main = sources.get("_MainTex") or sources.get("_BaseMap")
        if not main:
            raise ValueError(f"No supported base texture for {mat.m_Name}")
        maps = {"base": self.texture(self.dereference(main.m_Texture, "Texture2D"))}
        for field in ("_MaskTex", "_HairSpecTex", "_MouthTileTex"):
            if field not in sources:
                continue
            tex = self.dereference(sources[field].m_Texture, "Texture2D", optional=True)
            if tex is None:
                self.warnings.append(f"{mat.m_Name}: missing optional {field}. Check the shared bundles")
            else:
                maps[field] = self.texture(tex)
        return {"name": mat.m_Name, "maps": maps,
                "scale": [main.m_Scale.x, main.m_Scale.y],
                "offset": [main.m_Offset.x, main.m_Offset.y]}

    def geometry(self, obj, renderer, materials):
        skinned = hasattr(renderer, "m_Bones")
        owner = renderer if skinned else self.component(obj, "MeshFilter")
        mesh = self.dereference(owner.m_Mesh, "Mesh")
        chain = self.lineage(self.component(obj, "Transform"))
        return self.mesh_data(mesh, obj.m_Name, materials, [local_transform(t) for t in chain], renderer)

    def mesh_data(self, mesh, name, materials, transform, renderer=None, *, archive=False):
        data = decode_mesh(mesh)
        triangles = data.get_triangles()
        if len(triangles) != len(materials) and not archive:
            raise ValueError(f"{name}: submesh and material counts differ")
        uv = [getattr(data, f"m_UV{i}", None) for i in range(8)]
        if (not archive and not uv[0]) or any(len(layer) != len(data.m_Vertices) for layer in uv if layer):
            raise ValueError(f"{name}: missing or incomplete UVs")
        record = {"name": name, "materials": materials, "vertices": data.m_Vertices,
                  "normals": data.m_Normals, "triangles": triangles,
                  "uv": {f"UV{i}": v for i, v in enumerate(uv) if v},
                  "transform": transform, "bones": []}
        if archive and data.m_Colors:
            record["colors"] = data.m_Colors
        if hasattr(renderer, "m_Bones"):
            if not renderer.m_Bones or len(renderer.m_Bones) != len(mesh.m_BindPose):
                raise ValueError(f"{name}: missing or incomplete bind pose")
            record.update(bones=[self.bone(p) for p in renderer.m_Bones],
                          bind=[[[getattr(m, f"e{i}{j}") for j in range(4)] for i in range(4)]
                                for m in mesh.m_BindPose],
                          weights=skin_weights(data.m_BoneIndices, data.m_BoneWeights,
                                               len(data.m_Vertices)), indices=data.m_BoneIndices)
        separate_backfaces(record)
        return record

    def read(self, key, name, body=None, files_only=False):
        self.key = key
        files = self.load(self.root, name)
        renderers = {}
        for asset in files:
            for record in asset.objects.values():
                if record.type.name not in ("SkinnedMeshRenderer", "MeshRenderer"):
                    continue
                renderer = record.read()
                obj = self.dereference(renderer.m_GameObject, "GameObject")
                if not obj.m_Name.casefold().startswith(key + "_"):
                    continue
                renderers.setdefault(obj.m_Name, []).append((obj, renderer))
        meshes = []
        for part in select_parts(key, renderers, body):
            if len(renderers[part]) != 1:
                raise ValueError(f"Multiple renderers for {part}. Inspect the source manually")
            obj, renderer = renderers[part][0]
            materials = [self.material(p) for p in renderer.m_Materials]
            if not files_only:
                meshes.append(self.geometry(obj, renderer, materials))
            else:
                owner = renderer if hasattr(renderer, "m_Bones") else self.component(obj, "MeshFilter")
                self.dereference(owner.m_Mesh, "Mesh")
        return {"key": key, "meshes": meshes, "bones": self.bones}

    def texture_image(self, name, tex, stage):
        return tex.image

    def save_textures(self, stage):
        for name, tex in self.textures.items():
            path = Path(stage) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                self.texture_image(name, tex, stage).save(stream, format="PNG")
