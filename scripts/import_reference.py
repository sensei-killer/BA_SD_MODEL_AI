"""Build a portable, editable reference in a clean background Blender process."""

import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector


# Unity world to Blender world. The reflection also changes triangle winding.
WORLD = Matrix(((-1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
MIRROR = Matrix.Diagonal((-1.0, 1.0, 1.0, 1.0))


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
        if Path(filename).name != filename:
            raise ValueError("Expected a local texture filename")
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(folder / filename), check_existing=True)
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
            tree.links.new(node.outputs["Alpha"], shader.inputs["Alpha"])
            tree.nodes.active = node
        elif role in ("_MaskTex", "_HairSpecTex"):
            node.image.colorspace_settings.name = "Non-Color"
            node.image.alpha_mode = "CHANNEL_PACKED"
    return mat


def make_mesh(part, rig, folder, cache):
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
    bpy.context.scene.collection.objects.link(obj)
    for info in part["materials"]:
        mesh.materials.append(material(info, folder, cache))
    slots = [i for i, group in enumerate(part["triangles"]) for _ in group]
    mesh.polygons.foreach_set("material_index", slots)
    for name, uv in part["uv"].items():
        layer = mesh.uv_layers.new(name=name)
        for loop in mesh.loops:
            layer.data[loop.index].uv = uv[loop.vertex_index][:2]
    mesh.uv_layers.active_index = 0
    mesh.uv_layers[0].active_render = True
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


def main():
    payload, folder = map(Path, sys.argv[sys.argv.index("--") + 1:])
    data = json.loads(payload.read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = make_rig(data)
    cache = {}
    objects = [make_mesh(part, rig, folder, cache) for part in data["meshes"]]
    bpy.context.view_layer.update()
    frame_reference(objects)
    for image in bpy.data.images:
        if image.source == "FILE":
            image.pack()
            image.filepath = "//" + Path(image.filepath).name
            for packed in image.packed_files:
                packed.filepath = image.filepath
    scene = bpy.context.scene
    scene.view_settings.view_transform = "Standard"
    scene["reference"] = "Static base-color preview. Game shaders and animation are not included."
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
                                     or any(p.filepath != img.filepath for p in img.packed_files)):
            raise ValueError(f"Missing or nonportable texture: {img.name}")
    print("RESULT", json.dumps({"reference": path.name, "meshes": len(data["meshes"])}))


if __name__ == "__main__":
    main()
