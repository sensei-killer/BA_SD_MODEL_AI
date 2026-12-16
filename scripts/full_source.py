"""Collect the selected character or its full library from local asset references."""

from collections import defaultdict
from pathlib import Path
import re
import struct

if __package__:
    from .character_source import CharacterSource, local_transform, object_id
else:
    from character_source import CharacterSource, local_transform, object_id


VISUAL_TYPES = {"Mesh", "Material", "Texture2D", "Sprite", "MeshRenderer",
                "SkinnedMeshRenderer", "ParticleSystemRenderer", "TrailRenderer", "LineRenderer"}
BUILTINS = {"unity default resources", "unity_builtin_extra", "unity default extra"}
BASE_MAPS = ("_MainTex", "_BaseMap", "_Tex_Main", "_Main_TexRGBA", "_Texture", "_Texture1")
EXTRA = re.compile(
    r"(?:^|[/_. -])(?:ol|outlines?|[vs]?fx|effects?|particles?|cut[_ -]?in|cutscene|"
    r"ex|skill(?:cut)?|scenario|scenes?|background|stage)\d*(?=$|[/_. -])", re.I)


def model_path(key, path):
    """Only model containers may contribute renderers to a character export."""
    path = path.replace("\\", "/").casefold()
    prefix = f"assets/_mx/characters/{key}/model/"
    return path.startswith(prefix) and path.endswith(".fbx") and not EXTRA.search(path[len(prefix):])


def core_part(key, name):
    """Recognize the renderer label even if the source mesh uses an older asset key."""
    return bool(re.fullmatch(re.escape(key) + r"_(?:cafe_)?(?:body\d*|head|hair|face|halo)(?:_mesh)?",
                             name, re.I))


def numbered_body(name):
    return re.search(r"_body(\d+)(?:_mesh)?$", name, re.I)


def model_branch(key, path, cafe):
    """A separate cafe rig shares the main halo but owns its own body and props."""
    stem = Path(path.replace("\\", "/")).stem.casefold()
    if cafe:
        return stem in (key + "_cafeonly_mesh", key + "_cafeonly_halo", key + "_halo")
    return not stem.startswith(key + "_cafeonly_")


def wearable_label(path, paired):
    """Ignore a misleading suffix only on base objects with their own separate outline."""
    if path.rsplit("/", 1)[-1].casefold() in paired:
        return path[:-len("_Outline")]
    return path


def source_scope(key, filename):
    """Match an exact key, including any variant suffix, in known bundle families."""
    families = (("assets-_mx-characters-", "-_mxdependency-", "Character"),
                ("character-", "-_mxload-", "Prefabs"),
                ("assets-_mx-scenes-skillcut-", "-_mxdependency-", "Scene"))
    for prefix, middle, role in families:
        if filename.casefold().startswith(prefix + key + middle):
            return role
    return None


def container_scope(key, path, scope):
    """Use complete directory components. An unrelated entry in a shared file never qualifies."""
    path = path.replace("\\", "/").casefold()
    folder = {"Character": "characters", "Prefabs": "addressableasset/character",
              "Scene": "scenes/skillcut"}[scope]
    prefix = f"assets/_mx/{folder}/{key}/"
    if not path.startswith(prefix):
        return None
    if scope == "Character" and path[len(prefix):].startswith(("effect/", "effects/", "fx/")):
        return "Effects"
    return scope


def references(bundle, info):
    start, size = info.preloadIndex, info.preloadSize
    if start < 0 or size < 0 or start + size > len(bundle.m_PreloadTable):
        raise ValueError("Invalid container preload range")
    yield info.asset
    yield from bundle.m_PreloadTable[start:start + size]


def unique_name(name, taken):
    """Keep the source name when possible, even when several bundles use the same label."""
    result, number = name, 1
    while result.casefold() in taken:
        number += 1
        result = f"{name}_{number}"
    taken.add(result.casefold())
    return result


def identity(obj):
    cab, number = object_id(obj)
    return f"{cab}:{number}"


def pair(v):
    return [v.x, v.y]


def displayed_outfit(outfits, body):
    if not body:
        return min(outfits, default=None)
    matches = [n for n in outfits if n.casefold() == body.casefold()]
    if len(matches) != 1:
        raise ValueError("Choose --body from: " + (", ".join(sorted(outfits)) or "no numbered bodies"))
    return matches[0]


def bc6h_dds(width, height, levels, payload):
    """Retain the original unsigned BC6H blocks and mip chain in a DDS DX10 container."""
    sizes = [max(1, ((width >> n) + 3) // 4) * max(1, ((height >> n) + 3) // 4) * 16
             for n in range(levels)]
    if not sizes or len(payload) != sum(sizes):
        raise ValueError("Unexpected BC6H texture data size")
    flags = 0x81007 | (0x20000 if levels > 1 else 0)
    caps = 0x1000 | (0x400008 if levels > 1 else 0)
    header = struct.pack("<7I", 124, flags, height, width, sizes[0], 0, levels) + bytes(44)
    pixel_format = struct.pack("<II4s5I", 32, 4, b"DX10", 0, 0, 0, 0, 0)
    extra = struct.pack("<5I", 95, 3, 0, 1, 0)
    return b"DDS " + header + pixel_format + struct.pack("<5I", caps, 0, 0, 0, 0) + extra + payload


class FullSource(CharacterSource):
    """Collect a full library only when explicitly requested."""

    mode = "full"

    def __init__(self, *args):
        super().__init__(*args)
        self.bundles = {}
        self.seen = set()
        self.ranges = set()
        self.builtins = set()
        self.items = defaultdict(dict)
        self.roles = defaultdict(set)
        self.paths = defaultdict(set)
        self.materials, self.images, self.renderers = {}, {}, []
        self.mat_names, self.mesh_names = set(), set()
        self.instances = defaultdict(list)
        self.particle_materials = defaultdict(list)
        self.bone_names, self.taken_bones = {}, set()

    def bone_name(self, name, transform):
        # Separate prop rigs can repeat an entire hierarchy's names.
        ident = object_id(transform)
        if ident not in self.bone_names:
            self.bone_names[ident] = unique_name(name, self.taken_bones)
        return self.bone_names[ident]

    def bundle(self, asset):
        key = asset.name.casefold()
        if key not in self.bundles:
            record = next((r for r in asset.objects.values() if r.type.name == "AssetBundle"), None)
            self.bundles[key] = self.decode(record) if record else None
        return self.bundles[key]

    def linked(self, ptr, expected=None):
        if not ptr.m_PathID:
            return None
        if ptr.m_FileID and 1 <= ptr.m_FileID <= len(ptr.assetsfile.externals):
            cab = ptr.assetsfile.externals[ptr.m_FileID - 1].name.casefold()
            if cab in BUILTINS:
                self.builtins.add(f"{cab}:{ptr.m_PathID}")
                return None
        return self.record(ptr, expected)

    def collect(self, record, role, path=None):
        kind = record.type.name
        if kind not in VISUAL_TYPES:
            return
        ident = record.assets_file.name.casefold(), record.path_id
        self.roles[ident].add(role)
        if path:
            self.paths[ident].add(path)
        self.items[kind][ident] = record

    def collect_entry(self, bundle, path, info, role):
        # A single FBX can have multiple entries, each with a separate preload range.
        marker = (object_id(bundle), path, info.preloadIndex, info.preloadSize, info.asset.m_PathID)
        if marker in self.ranges:
            return
        self.ranges.add(marker)
        for ptr in references(bundle, info):
            if not ptr.m_PathID:
                continue
            if ptr.m_FileID and 1 <= ptr.m_FileID <= len(ptr.assetsfile.externals):
                cab = ptr.assetsfile.externals[ptr.m_FileID - 1].name.casefold()
                owners = self.owners.get(cab, [])
                if len(owners) == 1:
                    types = self.rows.get(owners[0][1], {}).get("types", {})
                    if types and not (VISUAL_TYPES | {"GameObject"}).intersection(types):
                        continue
            record = self.linked(ptr)
            if not record:
                continue
            self.collect(record, role, path if not ptr.m_FileID else None)
            if record.type.name == "GameObject" and ptr.m_FileID:
                self.collect_prefab(record)

    def collect_prefab(self, record):
        ident = record.assets_file.name.casefold(), record.path_id
        if ident in self.seen:
            return
        self.seen.add(ident)
        external = self.bundle(record.assets_file)
        if external:
            for path, info in external.m_Container:
                if info.asset.m_FileID or info.asset.m_PathID != record.path_id:
                    continue
                # Shared effects referenced by a timeline own just this prefab's range.
                if path.casefold().endswith(".prefab") and "/effect/" in path.casefold():
                    self.collect_entry(external, path, info, "Effects")

    def scan(self, selected):
        for name in sorted(self.rows):
            scope = source_scope(self.key, name)
            if not scope:
                continue
            types = self.rows[name].get("types", {})
            if not (VISUAL_TYPES | {"MonoBehaviour"}).intersection(types):
                continue
            matched = False
            for asset in self.load(self.root, name):
                bundle = self.bundle(asset)
                if not bundle:
                    continue
                for path, info in bundle.m_Container:
                    role = container_scope(self.key, path, scope)
                    if role:
                        matched = True
                        self.collect_entry(bundle, path, info, role)
            if not matched:
                if name == selected:
                    raise ValueError("No matching container path in the selected character mesh bundle")
                self.warnings.append(f"No matching container entry in {name}")

    def image(self, tex, role):
        ident = object_id(tex)
        self.roles[ident].add(role)
        if ident not in self.images:
            filename = self.texture(tex, allow_duplicates=True)
            self.images[ident] = {"file": filename, "source": identity(tex), "name": tex.m_Name,
                                  "size": [tex.m_Width, tex.m_Height], "format": tex.m_TextureFormat}
        return self.images[ident]["file"]

    def texture_image(self, name, tex, stage):
        if tex.m_TextureFormat != 24:
            return tex.image
        # BC6H is RGB. The PNG is a display copy and cannot represent the full HDR range.
        from PIL import Image
        raw = tex.get_image_data()
        w, h = tex.m_Width, tex.m_Height
        dds = Path(name).with_suffix(".dds").as_posix()
        with (stage / dds).open("xb") as stream:
            stream.write(bc6h_dds(w, h, max(1, tex.m_MipCount), raw))
        self.images[object_id(tex)]["hdr_source"] = dds
        return Image.frombytes("RGB", (w, h), raw, "bcn", 6).transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    def organize_textures(self):
        paths = {}
        for ident, image in self.images.items():
            role = self.role(ident)
            if role == "Prefabs":
                role = "Character"
            filename = image["file"]
            image["file"] = paths[filename] = f"textures/{role}/{filename}"
        self.textures = {paths[k]: v for k, v in self.textures.items()}
        for mat in self.materials.values():
            mat["maps"] = {label: paths[file] for label, file in mat["maps"].items()}
            for slot in mat["slots"].values():
                slot["file"] = paths[slot["file"]]

    def library_material(self, mat, role):
        ident = object_id(mat)
        self.roles[ident].add(role)
        if ident in self.materials:
            return self.materials[ident]
        name = unique_name(mat.m_Name or "Material", self.mat_names)
        slots = {}
        for field, env in mat.m_SavedProperties.m_TexEnvs:
            record = self.linked(env.m_Texture)
            if not record:
                continue
            if record.type.name != "Texture2D":
                self.warnings.append(f"{name} {field}: unsupported {record.type.name}")
                continue
            image = self.image(self.decode(record), role)
            slots[field] = {"file": image, "scale": pair(env.m_Scale), "offset": pair(env.m_Offset)}
        color = next((field for field in BASE_MAPS if field in slots), None)
        main = slots.get(color, {})
        maps = {"base" if field == color else field: item["file"] for field, item in slots.items()}
        result = {"name": name, "original": mat.m_Name, "source": identity(mat),
                  "scale": main.get("scale", [1, 1]), "offset": main.get("offset", [0, 0]),
                  "maps": maps, "color_slot": color, "slots": slots}
        self.materials[ident] = result
        return result

    def renderer_info(self, component, role):
        obj = self.dereference(component.m_GameObject, "GameObject")
        chain = self.lineage(self.component(obj, "Transform"))
        names = [self.dereference(t.m_GameObject, "GameObject").m_Name for t in chain]
        kind = component.object_reader.type.name
        info = {"path": "/".join(names), "role": role, "type": kind, "id": identity(component),
                "enabled": bool(component.m_Enabled), "active": bool(obj.m_IsActive),
                "transform": [local_transform(t) for t in chain], "meshes": []}
        return obj, info

    def renderer_materials(self, info, pointers):
        materials = []
        for ptr in pointers:
            record = self.linked(ptr, "Material")
            if record:
                materials.append(self.library_material(self.decode(record), info["role"]))
            else:
                materials.append(None)
        info["materials"] = [m["name"] if m else None for m in materials]
        self.renderers.append(info)
        return materials

    def renderer_mesh(self, obj, component):
        owner = component if hasattr(component, "m_Mesh") else self.component(obj, "MeshFilter")
        return owner.m_Mesh

    def renderer(self, component, role):
        obj, info = self.renderer_info(component, role)
        kind = info["type"]
        materials = self.renderer_materials(info, component.m_Materials)
        if kind == "ParticleSystemRenderer":
            pointers = [getattr(component, f, None) for f in ("m_Mesh", "m_Mesh1", "m_Mesh2", "m_Mesh3")]
        elif kind in ("SkinnedMeshRenderer", "MeshRenderer"):
            pointers = [self.renderer_mesh(obj, component)]
        else:
            return
        for ptr in pointers:
            if ptr is None:
                continue
            mesh_record = self.linked(ptr, "Mesh")
            if not mesh_record:
                continue
            self.collect(mesh_record, role)
            mesh = self.decode(mesh_record)
            ident = object_id(mesh)
            info["meshes"].append(identity(mesh))
            if kind == "ParticleSystemRenderer":
                self.particle_materials[ident].extend(m for m in materials if m)
            else:
                self.instances[ident].append((info, component, materials))

    def role(self, ident):
        return next(role for role in ("Character", "Scene", "Effects", "Prefabs")
                    if role in self.roles[ident])

    def choose(self, ident):
        """Pick one editable instance per source mesh."""
        instances = self.instances[ident]
        if not instances:
            return None, None, []

        def rank(item):
            info = item[0]
            root = info["path"].split("/")[0].casefold()
            has_maps = (any(m and m["maps"] for m in item[2]) if item[2] is not None
                        else any(p.m_PathID for p in item[1].m_Materials))
            return (info["role"] != "Character", root != self.key, not has_maps, info["path"], info["id"])

        return min(instances, key=rank)

    def selected_meshes(self, body):
        base_skins = {}
        candidates = []
        for ident, record in self.items["Mesh"].items():
            mesh = self.decode(record)
            info, renderer, mats = self.choose(ident)
            role = self.role(ident)
            if mesh.m_Name.casefold().startswith("ol_"):
                role = "Outlines"
            elif (self.mode == "full" and role == "Character" and info and
                  info["path"].split("/")[0].casefold() == self.key + "_cafeonly_mesh"):
                role = "Other outfits"
            elif role == "Character" and info and (
                    "cutin" in info["path"].casefold() or info["path"].casefold().startswith(
                        (self.key + "_ex_", self.key + "_skill_"))):
                role = "Effects"
            elif role == "Prefabs":
                role = "Attachments"
            elif role == "Character" and not (core_part(self.key, mesh.m_Name) or
                                               (info and core_part(self.key, info["path"].split("/")[-1]))):
                role = "Attachments"
            if info and info["role"] == "Character" and hasattr(renderer, "m_Bones"):
                base_skins.setdefault(tuple(mesh.m_BoneNameHashes), []).append((info, renderer))
            candidates.append((ident, mesh, role, info, renderer, mats))

        outfits = sorted(m.m_Name for _, m, role, *_ in candidates
                         if role == "Character" and numbered_body(m.m_Name))
        self.outfits = outfits
        self.displayed = displayed_outfit(outfits, body)
        for ident, mesh, role, info, renderer, mats in candidates:
            if mesh.m_Name in outfits and mesh.m_Name != self.displayed:
                role = "Other outfits"
            transform = info["transform"] if info else []
            if role == "Outlines" and mesh.m_BindPose:
                donors = base_skins.get(tuple(mesh.m_BoneNameHashes), [])
                if len(donors) == 1 and mesh.m_BoneNameHashes:
                    transform, renderer = donors[0][0]["transform"], donors[0][1]
            if mats is not None and self.particle_materials[ident] and not any(m and m["maps"] for m in mats):
                mats = self.particle_materials[ident][:1]
            yield ident, mesh, role, info, renderer, mats, transform

    def build_meshes(self, files_only, body):
        parts, catalog = [], []
        for ident, mesh, role, info, renderer, mats, transform in self.selected_meshes(body):
            label = (info or {}).get("display_name", mesh.m_Name)
            name = unique_name(label or "Mesh", self.mesh_names)
            # Keep unassigned slots without shifting the following submesh indices.
            count = len(mesh.m_SubMeshes)
            mats = (mats + [mats[-1] if mats else None] * count)[:count]
            catalog.append({"name": name, "original": mesh.m_Name, "source": identity(mesh),
                            "group": role, "paths": sorted(self.paths[ident]),
                            "renderer": info["id"] if info else None,
                            "materials": [m["name"] if m else None for m in mats]})
            if files_only:
                for ptr in getattr(renderer, "m_Bones", None) or []:
                    self.bone(ptr)
                continue
            if mesh.m_BindPose and not getattr(renderer, "m_Bones", None):
                self.warnings.append(f"{name}: no matching skeleton, saved as static geometry")
                renderer = None
            part = self.mesh_data(mesh, name, mats, transform, renderer, archive=True)
            part["group"] = role
            part["source"] = identity(mesh)
            parts.append(part)
            catalog[-1].update(vertices=len(part["vertices"]), triangles=sum(map(len, part["triangles"])),
                               bones=len(part["bones"]), uv=list(part["uv"]))
            if "backface_sources" in part:
                catalog[-1]["backface_sources"] = part["backface_sources"]
        return parts, catalog

    def collect_sources(self, name):
        self.scan(name)
        for kind in sorted(VISUAL_TYPES):
            if kind.endswith("Renderer"):
                for ident, record in self.items[kind].items():
                    self.renderer(self.decode(record), self.role(ident))
        for ident, record in self.items["Material"].items():
            self.library_material(self.decode(record), self.role(ident))
        for ident, record in self.items["Texture2D"].items():
            self.image(self.decode(record), self.role(ident))
        for ident, record in self.items["Sprite"].items():
            sprite = self.decode(record)
            texture = self.linked(sprite.m_RD.texture, "Texture2D")
            if texture:
                self.image(self.decode(texture), self.role(ident))

    def read(self, key, name, body=None, files_only=False):
        self.key = key
        self.mesh_names.add(key.casefold())
        self.collect_sources(name)
        meshes, catalog = self.build_meshes(files_only, body)
        self.organize_textures()
        for group in (self.materials, self.images):
            for ident, entry in group.items():
                entry.update(roles=sorted(self.roles[ident]), paths=sorted(self.paths[ident]))
        self.library = {"displayed_body": self.displayed,
                        "bundles": {asset.name.casefold(): path.name for path, files in self.loaded.items()
                                    for asset in files},
                        "meshes": catalog, "materials": list(self.materials.values()),
                        "textures": list(self.images.values()), "renderers": self.renderers,
                        "engine_resources": sorted(self.builtins)}
        return {"key": key, "meshes": meshes, "bones": self.bones, "archive": True, "mode": self.mode,
                "materials": self.library["materials"], "images": list(self.textures)}


class ModelSource(FullSource):
    """Follow only renderers on the selected model and the maps assigned to those parts."""

    mode = "character"

    def __init__(self, *args, cafe=False):
        super().__init__(*args)
        self.cafe = cafe
        self.paired = set()
        self.has_cafe = False
        self.prefab_slots = None
        self.preview_settings = {}

    def library_material(self, mat, role):
        info = super().library_material(mat, role)
        values = dict(getattr(mat.m_SavedProperties, "m_Floats", ()) or ())
        self.preview_settings[info["name"]] = values
        return info

    def collect_sources(self, name):
        # A model file can share a bundle with effects. Even a model's own preload
        # table can point to unrelated materials. Start with local renderers only.
        for asset in self.load(self.root, name):
            bundle = self.bundle(asset)
            if not bundle:
                continue
            for path, entry in bundle.m_Container:
                path = path.replace("\\", "/")
                if path.casefold().startswith(f"assets/_mx/characters/{self.key}/model/ol_") and (
                        path.casefold().endswith("_outline.mesh")):
                    self.paired.add(Path(path).stem[3:].casefold())
                if not model_path(self.key, path):
                    continue
                self.has_cafe |= Path(path).stem.casefold() == self.key + "_cafeonly_mesh"
                if not model_branch(self.key, path, self.cafe):
                    continue
                for ptr in references(bundle, entry):
                    if ptr.m_FileID or not ptr.m_PathID:
                        continue
                    record = asset.objects.get(ptr.m_PathID)
                    if record and record.type.name in ("SkinnedMeshRenderer", "MeshRenderer"):
                        self.collect(record, "Character", path)
        if self.cafe and not self.has_cafe:
            raise ValueError(f"No separate cafe model for {self.key}")
        for kind in ("MeshRenderer", "SkinnedMeshRenderer"):
            for ref, record in self.items[kind].items():
                component = self.decode(record)
                obj, info = self.renderer_info(component, "Character")
                if EXTRA.search(wearable_label(info["path"], self.paired)):
                    continue
                mesh_record = self.linked(self.renderer_mesh(obj, component), "Mesh")
                if not mesh_record:
                    continue
                mesh = self.decode(mesh_record)
                if EXTRA.search(wearable_label(mesh.m_Name, self.paired)):
                    continue
                self.collect(mesh_record, "Character")
                ident = object_id(mesh)
                self.paths[ident].update(self.paths[ref])
                info["meshes"].append(identity(mesh))
                self.instances[ident].append((info, component, None))
        if not self.instances:
            raise ValueError(f"No supported model renderers for {self.key}. Check the model paths")

    def selected_meshes(self, body):
        selected = list(super().selected_meshes(body))
        if self.cafe and not any(role == "Character" and getattr(renderer, "m_Bones", None)
                                 and info["path"].split("/")[0].casefold() == self.key + "_cafeonly_mesh"
                                 for _, _, role, info, renderer, _, _ in selected):
            raise ValueError(f"No separate skinned cafe body for {self.key}")
        # A real garment can end in "_Outline". Require a separate outline mesh
        # and a joint shared with the selected body. Standalone stage rigs fail this check.
        def joints_of(renderer):
            for ptr in getattr(renderer, "m_Bones", ()) or ():
                if ptr.m_PathID:
                    yield object_id(self.dereference(ptr, "Transform"))

        joints = {joint for _, _, role, _, renderer, _, _ in selected
                  if self.paired and role == "Character" for joint in joints_of(renderer)}
        for ident, mesh, role, info, renderer, _, transform in selected:
            if role not in ("Character", "Attachments"):
                continue
            if mesh.m_Name.casefold() in self.paired:
                if not any(joint in joints for joint in joints_of(renderer)):
                    continue
                role = "Character"
                info["display_name"] = wearable_label(mesh.m_Name, self.paired)
            # Resolve only the chosen instance, outfit, and actual submesh slots.
            slots = renderer.m_Materials[:len(mesh.m_SubMeshes)]
            if role == "Attachments":
                slots = self.attachment_slots(info, slots, mesh)
            mats = self.renderer_materials(info, slots)
            if not mats or any(m is None or "base" not in m["maps"] for m in mats):
                self.warnings.append(f"{info['path']}: missing material or base map. Check source slots")
            yield ident, mesh, role, info, renderer, mats, transform

    def attachment_slots(self, info, slots, mesh):
        """Replace a placeholder only with the exact same renderer's prefab material."""
        if len(slots) != 1 or len(mesh.m_SubMeshes) != 1 or not slots[0].m_PathID:
            return slots
        record = self.linked(slots[0], "Material")
        if not record:
            return slots
        original = self.decode(record)
        if not re.search(r"(?:_white|^(?:\d+\s*-\s*)?default)$", original.m_Name, re.I):
            return slots
        root = self.key + ("_cafeonly" if self.cafe else "")
        model, _, part = info["path"].casefold().partition("/")
        if model != root + "_mesh" or not part:
            return slots
        if self.prefab_slots is None:
            self.prefab_slots = self.read_prefab_slots(root)
        matches = self.prefab_slots.get((part, info["type"]), [])
        if len(matches) == 1:
            renderer = matches[0]
            if (len(renderer.m_Materials) == 1 and renderer.m_Materials[0].m_PathID
                    and self.matches_prefab_mesh(mesh, renderer)):
                replacement = self.linked(renderer.m_Materials[0], "Material")
                if replacement and object_id(self.decode(replacement)) != object_id(original):
                    info["material_source"] = {"prefab_renderer": identity(renderer),
                                               "replaced": original.m_Name, "source": identity(original)}
                    return renderer.m_Materials
        self.warnings.append(f"{info['path']}: kept {original.m_Name}. No unique prefab replacement")
        return slots

    def matches_prefab_mesh(self, mesh, renderer):
        """A prefab may assign the same geometry or its outline counterpart."""
        obj = self.dereference(renderer.m_GameObject, "GameObject")
        ptr = self.renderer_mesh(obj, renderer)
        if not ptr.m_PathID:
            return False
        other = self.dereference(ptr, "Mesh")
        return (object_id(other) == object_id(mesh) or
                (object_id(other)[0] == object_id(mesh)[0]
                 and other.m_Name.casefold() == "ol_" + mesh.m_Name.casefold()
                 and len(other.m_SubMeshes) == 1 and len(other.m_BindPose) == len(mesh.m_BindPose)))

    def read_prefab_slots(self, root):
        """Read renderer assignments from one prefab without following its effects or meshes."""
        result = defaultdict(list)
        target = f"assets/_mx/addressableasset/character/{self.key}/{root}.prefab"
        seen = set()
        for name, row in self.rows.items():
            if source_scope(self.key, name) != "Prefabs" or not any(
                    row.get("types", {}).get(t) for t in ("MeshRenderer", "SkinnedMeshRenderer")):
                continue
            for asset in self.load(self.root, name):
                bundle = self.bundle(asset)
                if not bundle:
                    continue
                for path, entry in bundle.m_Container:
                    if path.replace("\\", "/").casefold() != target:
                        continue
                    for ptr in references(bundle, entry):
                        if ptr.m_FileID or not ptr.m_PathID:
                            continue
                        record = asset.objects.get(ptr.m_PathID)
                        if not record or record.type.name not in ("MeshRenderer", "SkinnedMeshRenderer"):
                            continue
                        renderer = self.decode(record)
                        if object_id(renderer) in seen:
                            continue
                        seen.add(object_id(renderer))
                        _, info = self.renderer_info(renderer, "Prefabs")
                        owner, _, part = info["path"].casefold().partition("/")
                        if owner == root and part:
                            result[part, info["type"]].append(renderer)
        return result
