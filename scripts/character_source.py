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


class CharacterSource:
    def __init__(self, index, rows, root, preload, source_path):
        self.rows, self.root, self.preload = rows, root, preload
        self.source_path = source_path
        self.used, self.warnings = [], []
        self.textures, self.bones, self.bone_ids = {}, {}, {}
        self.assets, self.objects, self.owners = {}, {}, {}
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
        if path in self.used:
            return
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
        return files

    def dereference(self, ptr, expected, optional=False):
        """Resolve a path ID only inside its owning serialized file."""
        if not ptr.m_PathID:
            raise ValueError(f"Null {expected} reference")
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
        if record is None or record.type.name != expected:
            raise ValueError(f"Missing {expected} {ptr.m_PathID} in {asset.name}. Check the index")
        ident = (asset.name.casefold(), ptr.m_PathID)
        if ident not in self.objects:
            self.objects[ident] = record.read()
        return self.objects[ident]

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

    def bone(self, ptr):
        chain = self.lineage(self.dereference(ptr, "Transform"))
        parent, transforms = None, []
        for t in chain:
            transforms.append(local_transform(t))
            name = self.dereference(t.m_GameObject, "GameObject").m_Name
            if t is chain[0] and len(chain) > 1 and name.casefold() == self.key + "_mesh":
                continue
            if self.bone_ids.setdefault(name, object_id(t)) != object_id(t):
                raise ValueError(f"Ambiguous bone name: {name}")
            self.bones.setdefault(name, {"parent": parent, "transform": transforms.copy()})
            parent = name
        return parent

    def texture(self, obj):
        stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", obj.m_Name).strip(" .")
        if not stem or re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", stem, re.I):
            raise ValueError("Unsupported texture name")
        if stem.casefold().startswith(self.key + "_"):
            stem = self.key + stem[len(self.key):]
        name = stem + ".png"
        for existing, tex in self.textures.items():
            if existing.casefold() == name.casefold():
                if object_id(tex) != object_id(obj):
                    raise ValueError(f"Conflicting texture filenames: {name}")
                return existing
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
        from UnityPy.helpers.MeshHelper import MeshHandler

        skinned = hasattr(renderer, "m_Bones")
        owner = renderer if skinned else self.component(obj, "MeshFilter")
        mesh = self.dereference(owner.m_Mesh, "Mesh")
        data = MeshHandler(mesh)
        data.process()
        triangles = data.get_triangles()
        if len(triangles) != len(materials):
            raise ValueError(f"{obj.m_Name}: submesh and material counts differ")
        uv = [getattr(data, f"m_UV{i}", None) for i in range(8)]
        if not uv[0] or any(len(layer) != len(data.m_Vertices) for layer in uv if layer):
            raise ValueError(f"{obj.m_Name}: missing or incomplete UVs")
        record = {"name": obj.m_Name, "materials": materials, "vertices": data.m_Vertices,
                  "normals": data.m_Normals, "triangles": triangles,
                  "uv": {f"UV{i}": v for i, v in enumerate(uv) if v},
                  "transform": [local_transform(t) for t in self.lineage(self.component(obj, "Transform"))],
                  "bones": []}
        if skinned:
            if not renderer.m_Bones or len(renderer.m_Bones) != len(mesh.m_BindPose):
                raise ValueError(f"{obj.m_Name}: missing or incomplete bind pose")
            record.update(bones=[self.bone(p) for p in renderer.m_Bones],
                          bind=[[[getattr(m, f"e{i}{j}") for j in range(4)] for i in range(4)]
                                for m in mesh.m_BindPose],
                          weights=data.m_BoneWeights, indices=data.m_BoneIndices)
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

    def save_textures(self, stage):
        for name, tex in self.textures.items():
            with (Path(stage) / name).open("xb") as stream:
                tex.image.save(stream, format="PNG")
