"""Build a portable, editable reference in a clean background Blender process."""

import json
from pathlib import Path
import shutil
import sys
import tempfile

import bpy
from mathutils import Matrix, Quaternion, Vector


# Unity world to Blender world. The reflection also changes triangle winding.
WORLD = Matrix(((-1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
MIRROR = Matrix.Diagonal((-1.0, 1.0, 1.0, 1.0))
VISIBLE_GROUPS = {"Character", "Attachments"}


def world(chain):
    result = WORLD.copy()
    for pos, quat, scale in chain:
        result = result @ Matrix.LocRotScale(Vector(pos), Quaternion(quat).normalized(), Vector(scale))
    return result


def make_rig(data):
    poses = {}
    for part in data["meshes"]:
        transform = world(part["transform"])
        for name, bind in zip(part["bones"], part.get("bind", []), strict=True):
            # Flip one local axis so the bone basis is right-handed after conversion.
            pose = transform @ Matrix(bind).inverted() @ MIRROR
            if name in poses and (poses[name].translation - pose.translation).length > 0.0001:
                raise ValueError(f"Conflicting bind positions for {name}")
            poses[name] = pose
    if not poses:
        raise ValueError("No skinned character mesh")
    arm = bpy.data.armatures.new(data["key"])
    arm.display_type = "STICK"
    rig = bpy.data.objects.new(data["key"], arm)
    bpy.context.scene.collection.objects.link(rig)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for name, info in data["bones"].items():
        matrix = poses.get(name)
        if matrix is None:
            matrix = world(info["transform"]) @ MIRROR
        bone = arm.edit_bones.new(name)
        if bone.name != name:
            raise ValueError(f"Unsupported bone name: {name}")
        bone.head = matrix.translation
        bone.tail = bone.head + Vector((0, 0.025, 0))
        bone.matrix = Matrix.LocRotScale(matrix.translation, matrix.to_quaternion(), None)
        bone.use_deform = name in poses
    for name, info in data["bones"].items():
        if info["parent"]:
            arm.edit_bones[name].parent = arm.edit_bones[info["parent"]]
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.select_set(False)
    return rig


def local_image(folder, filename):
    path = (folder / filename).resolve(strict=True)
    if not path.is_relative_to(folder.resolve()) or path.suffix.lower() != ".png":
        raise ValueError("Expected a local PNG texture")
    return bpy.data.images.load(str(path), check_existing=True)


def material(info, folder, cache):
    name = info["name"]
    if name in cache:
        old_info, mat = cache[name]
        if old_info != info:
            raise ValueError(f"Conflicting material definitions for {name}")
        return mat
    mat = bpy.data.materials.new(name)
    cache[name] = (info, mat)
    if not mat.node_tree:
        mat.use_nodes = True
    tree = mat.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    for i, (role, filename) in enumerate(info["maps"].items()):
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = local_image(folder, filename)
        node.label = role
        node.location = (-510, 300 - i * 310)
        if role == "base":
            if info["scale"] != [1, 1] or info["offset"] != [0, 0]:
                coords = tree.nodes.new("ShaderNodeTexCoord")
                coords.location = (-1020, 300)
                mapping = tree.nodes.new("ShaderNodeMapping")
                mapping.location = (-780, 300)
                mapping.inputs["Scale"].default_value = (*info["scale"], 1)
                mapping.inputs["Location"].default_value = (*info["offset"], 0)
                tree.links.new(coords.outputs["UV"], mapping.inputs["Vector"])
                tree.links.new(mapping.outputs["Vector"], node.inputs["Vector"])
            tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
            if node.image.depth not in (8, 24, 48, 96):
                tree.links.new(node.outputs["Alpha"], shader.inputs["Alpha"])
            tree.nodes.active = node
        elif role in ("_MaskTex", "_HairSpecTex"):
            node.image.colorspace_settings.name = "Non-Color"
            node.image.alpha_mode = "CHANNEL_PACKED"
    return mat


def make_mesh(part, rig, folder, cache, collection=None):
    transform = world(part["transform"])
    points = [transform @ Vector(v[:3]) for v in part["vertices"]]
    flip = transform.to_3x3().determinant() < 0
    faces = [face[::-1] if flip else face for group in part["triangles"] for face in group]
    if not points or not faces:
        raise ValueError(f"Empty geometry for {part['name']}")
    mesh = bpy.data.meshes.new(part["name"])
    mesh.from_pydata(points, [], faces)
    if mesh.validate():
        raise ValueError(f"Invalid source topology for {mesh.name}")
    obj = bpy.data.objects.new(part["name"], mesh)
    (collection or bpy.context.scene.collection).objects.link(obj)
    if part.get("source"):
        obj["source"] = part["source"]
        obj["group"] = part["group"]
    for info in part["materials"]:
        mesh.materials.append(material(info, folder, cache) if info else None)
    slots = [i for i, group in enumerate(part["triangles"]) for _ in group]
    mesh.polygons.foreach_set("material_index", slots)
    for name, uv in part["uv"].items():
        layer = mesh.uv_layers.new(name=name)
        for loop in mesh.loops:
            layer.data[loop.index].uv = uv[loop.vertex_index][:2]
    if mesh.uv_layers:
        mesh.uv_layers.active_index = 0
        mesh.uv_layers[0].active_render = True
    if part.get("colors"):
        colors = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="POINT")
        values = part["colors"]
        if len(values) != len(points):
            raise ValueError(f"Invalid vertex color count on {mesh.name}")
        divisor = 255.0 if any(max(color) > 1 for color in values) else 1.0
        for v, color in zip(colors.data, values, strict=True):
            v.color = tuple(c / divisor for c in color)
    mesh.shade_smooth()
    if part["normals"]:
        normal = transform.to_3x3().inverted().transposed()
        mesh.normals_split_custom_set_from_vertices(
            [(normal @ Vector(v[:3])).normalized() for v in part["normals"]])
    mesh.update()
    obj.parent = rig
    if part["bones"]:
        groups = [obj.vertex_groups.new(name=n) for n in part["bones"]]
        if len(part["weights"]) != len(points):
            raise ValueError(f"Incomplete weights on {obj.name}")
        for vertex, (ids, weights) in enumerate(zip(part["indices"], part["weights"], strict=True)):
            if min(weights) < 0 or abs(sum(weights) - 1) > 0.001:
                raise ValueError(f"Invalid source weight sum on {obj.name}, vertex {vertex}")
            for index, weight in zip(ids, weights, strict=True):
                if weight > 0:
                    if not 0 <= index < len(groups):
                        raise ValueError(f"Invalid bone index on {obj.name}, vertex {vertex}")
                    groups[index].add([vertex], weight, "ADD")
        obj.modifiers.new("Skin", "ARMATURE").object = rig
    return obj


def frame_reference(objects):
    points = [Vector(corner) for obj in objects for corner in obj.bound_box]
    low, high = (Vector([fn(x) for x in zip(*points)]) for fn in (min, max))
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type != "VIEW_3D":
            continue
        view = area.spaces.active
        view.shading.type = "SOLID"
        view.shading.light = "FLAT"
        view.shading.color_type = "TEXTURE"
        view.overlay.show_overlays = False
        region = view.region_3d
        region.view_perspective = "ORTHO"
        region.view_rotation = Vector((0, 1, 0)).to_track_quat("-Z", "Y")
        region.view_location = (low + high) / 2
        region.view_distance = max(high - low) * 1.5


def load_library(data, folder, cache):
    keep_unused = data.get("mode") != "character"
    groups = {}
    for name in dict.fromkeys(m["group"] for m in data["meshes"]):
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
        groups[name] = col
        if name not in VISIBLE_GROUPS:
            bpy.context.view_layer.layer_collection.children[col.name].hide_viewport = True
            col.hide_render = True
    for info in data["materials"]:
        mat = material(info, folder, cache)
        mat.use_fake_user = keep_unused
        mat["source"] = info["source"]
        mat["texture_slots"] = json.dumps(info["slots"])
    if keep_unused:
        for filename in data["images"]:
            local_image(folder, filename).use_fake_user = True
    return groups


def check_character(data):
    """Reject hidden parts and unassigned resources in a reopened character file."""
    meshes = {part["name"]: part["group"] for part in data["meshes"]}
    groups = set(meshes.values())
    if not groups <= VISIBLE_GROUPS or set(bpy.data.collections.keys()) != groups:
        raise ValueError("Unexpected character collections")
    if set(bpy.data.objects.keys()) != set(meshes) | {data["key"]} or len(bpy.data.meshes) != len(meshes):
        raise ValueError("Unexpected character objects")
    used = set()
    for name, group in meshes.items():
        obj = bpy.data.objects[name]
        if (not obj.visible_get() or obj.hide_render or obj.get("group") != group
                or obj.users_collection != (bpy.data.collections[group],)):
            raise ValueError(f"Unexpected character placement: {name}")
        used.update(m for m in obj.data.materials if m)
    if used != set(bpy.data.materials):
        raise ValueError("Unassigned character materials")
    images = {node.image for mat in used for node in mat.node_tree.nodes if node.type == "TEX_IMAGE"}
    if images != {img for img in bpy.data.images if img.source == "FILE"}:
        raise ValueError("Unassigned character textures")


def check_fbx_material(info, folder):
    """Check actual node assignments. A file can embed the right image and use RGB as opacity."""
    expected = Path(info["maps"]["base"]).name
    material = bpy.data.materials.get(info["name"])
    nodes = material.node_tree.nodes if material and material.node_tree else ()
    shader = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not shader:
        raise ValueError(f"FBX shader missing: {info['name']}")
    for channel, socket in (("Base Color", "Color"), ("Alpha", "Alpha")):
        value = shader.inputs[channel]
        if channel == "Alpha" and not value.links and value.default_value == 1:
            continue
        link = value.links[0] if value.links else None
        if not link or link.from_node.type != "TEX_IMAGE" or link.from_socket.name != socket:
            raise ValueError(f"FBX {channel} assignment changed: {info['name']}")
        image = link.from_node.image
        if not image or Path(image.filepath).name != expected or min(image.size) == 0:
            raise ValueError(f"FBX {channel} texture changed: {info['name']}")
        if channel == "Base Color" and (not image.packed_file or
                bytes(image.packed_file.data) != (folder / info["maps"]["base"]).read_bytes()):
            raise ValueError(f"FBX embedded image changed: {info['name']}")


def check_fbx_mesh(part, obj, flip):
    """Compare each triangle, slot, UV corner, and nonzero skin influence to its source."""
    mesh = obj.data
    for slot, original in zip(mesh.materials, part["materials"], strict=True):
        if original and (not slot or slot.name != original["name"]):
            raise ValueError(f"FBX material changed: {obj.name}, expected {original['name']}")
    expected = [(slot, tuple(reversed(face) if flip else face))
                for slot, group in enumerate(part["triangles"]) for face in group]
    if len(expected) != len(mesh.polygons):
        raise ValueError(f"FBX face count changed: {obj.name}")
    for poly, (slot, face) in zip(mesh.polygons, expected):
        if tuple(poly.vertices) != face or poly.material_index != slot:
            raise ValueError(f"FBX topology or material assignment changed: {obj.name}, face {poly.index}")
    for layer, values in zip(mesh.uv_layers, part["uv"].values(), strict=True):
        for loop in mesh.loops:
            if (layer.data[loop.index].uv - Vector(values[loop.vertex_index][:2])).length > 0.0001:
                raise ValueError(f"FBX {layer.name} changed: {obj.name}, corner {loop.index}")
    if not part["bones"]:
        return
    groups = [g.name for g in obj.vertex_groups]
    for v, ids, weights in zip(mesh.vertices, part["indices"], part["weights"], strict=True):
        assigned = {groups[g.group]: g.weight for g in v.groups if g.weight > 0}
        target = {part["bones"][i]: w for i, w in zip(ids, weights) if w > 0}
        if any(abs(assigned.get(k, 0) - target.get(k, 0)) > 0.0001 for k in assigned.keys() | target.keys()):
            raise ValueError(f"FBX weights changed: {obj.name}, vertex {v.index}")


def export_character(data, folder):
    """Keep the FBX focused on the rig and the displayed outfit. Verify a relocated copy."""
    path = folder / (data["key"] + ".fbx")
    parts = {p["name"]: p for p in data["meshes"] if p["group"] in VISIBLE_GROUPS}
    bpy.ops.object.select_all(action="DESELECT")
    for name in (*parts, data["key"]):
        bpy.data.objects[name].select_set(True)
    if "FINISHED" not in bpy.ops.export_scene.fbx(
            filepath=str(path), object_types={"MESH", "ARMATURE"}, use_selection=True,
            use_mesh_modifiers=False, add_leaf_bones=False, bake_anim=False,
            path_mode="COPY", embed_textures=True, use_metadata=False):
        raise ValueError("FBX export failed")
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        copy = Path(temp) / path.name
        shutil.copyfile(path, copy)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if "FINISHED" not in bpy.ops.wm.fbx_import(filepath=str(copy), use_anim=False):
            raise ValueError("FBX reimport failed")
        bpy.context.view_layer.update()
        actual = {obj.name: obj for obj in bpy.context.scene.objects if obj.type == "MESH"}
        rigs = [obj for obj in bpy.context.scene.objects if obj.type == "ARMATURE"]
        if set(actual) != set(parts) or len(rigs) != 1:
            raise ValueError(f"FBX objects changed: {sorted(actual)}")
        if set(rigs[0].data.bones.keys()) != set(data["bones"]):
            raise ValueError("FBX skeleton changed")
        for bone in rigs[0].data.bones:
            if (bone.parent.name if bone.parent else None) != data["bones"][bone.name]["parent"]:
                raise ValueError(f"FBX bone parent changed: {bone.name}")
        for name, part in parts.items():
            obj = actual[name]
            mesh = obj.data
            mesh.calc_loop_triangles()
            if (len(mesh.vertices) != len(part["vertices"])
                    or len(mesh.loop_triangles) != sum(map(len, part["triangles"]))
                    or len(mesh.uv_layers) != len(part["uv"])
                    or len(mesh.materials) != len(part["materials"])):
                raise ValueError(f"FBX geometry, UVs, or materials changed: {name}")
            if part["bones"] and (obj.find_armature() != rigs[0] or
                                  any(not v.groups for v in mesh.vertices)):
                raise ValueError(f"FBX skin binding changed: {name}")
            transform = world(part["transform"])
            if data["mode"] == "character":
                check_fbx_mesh(part, obj, transform.to_3x3().determinant() < 0)
            for v, point in zip(mesh.vertices, part["vertices"], strict=True):
                if (obj.matrix_world @ v.co - transform @ Vector(point[:3])).length > 0.0001:
                    raise ValueError(f"FBX vertex position changed on {name} at {v.index}")
        expected = {Path(m["maps"]["base"]).name for p in parts.values() for m in p["materials"]
                    if m and "base" in m["maps"]}
        present = {Path(img.filepath).name for img in bpy.data.images
                   if img.source == "FILE" and min(img.size) > 0}
        if expected - present:
            raise ValueError(f"Missing FBX base images: {sorted(expected - present)}")
        if data["mode"] == "character":
            for info in data["materials"]:
                if info["maps"].get("base"):
                    check_fbx_material(info, folder)
        return {"file": path.name, "meshes": list(parts), "bones": len(data["bones"]),
                "base_images": sorted(expected), "reimported": True}


def main():
    payload, folder = map(Path, sys.argv[sys.argv.index("--") + 1:])
    data = json.loads(payload.read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = make_rig(data)
    cache = {}
    archive = data.get("archive", False)
    character = data.get("mode") == "character"
    groups = load_library(data, folder, cache) if archive else {}
    objects = [make_mesh(part, rig, folder, cache, groups.get(part.get("group"))) for part in data["meshes"]]
    bpy.context.view_layer.update()
    primary = [obj for obj in objects if not archive or obj.get("group") == "Character"]
    frame_reference(objects if character else primary or objects)
    for image in bpy.data.images:
        if image.source == "FILE":
            image.pack()
            image.filepath = "//" + Path(image.filepath).relative_to(folder.resolve()).as_posix()
            for packed in image.packed_files:
                packed.filepath = image.filepath
    scene = bpy.context.scene
    scene.view_settings.view_transform = "Standard"
    scene["reference"] = "Static base-color preview. Game shaders and animation are not included."
    if archive:
        scene["character_library"] = True
        scope = "Character and attachments." if character else "Show hidden collections to inspect other parts."
        scene["library"] = scope + " See assets.json for placements and maps."
    path = folder / (data["key"] + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(path), relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    for part in data["meshes"]:
        obj = bpy.data.objects[part["name"]]
        if len(obj.data.vertices) != len(part["vertices"]) or len(obj.data.polygons) != sum(
                map(len, part["triangles"])):
            raise ValueError(f"Geometry changed on reopen: {obj.name}")
        if part["bones"] and not obj.find_armature():
            raise ValueError(f"Missing armature on {obj.name}")
    for img in bpy.data.images:
        if img.source == "FILE" and (not img.packed_file or not img.filepath.startswith("//")
                                     or any(Path(p.filepath) != Path(img.filepath) for p in img.packed_files)):
            raise ValueError(f"Missing or nonportable texture: {img.name}")
    result = {"reference": path.name, "meshes": len(data["meshes"])}
    if archive:
        present = {Path(img.filepath.removeprefix("//")).as_posix() for img in bpy.data.images
                   if img.source == "FILE"}
        if set(data["images"]) != present:
            raise ValueError(f"Texture list changed on reopen: {sorted(set(data['images']) ^ present)[:8]}")
        if len(bpy.data.materials) != len(data["materials"]):
            raise ValueError("Material list changed on reopen")
        if character:
            check_character(data)
        result["fbx"] = export_character(data, folder)
        (folder / "fbx.json").write_text(json.dumps(result["fbx"], indent=2), encoding="utf-8")
    print("RESULT", json.dumps(result))


if __name__ == "__main__":
    main()
