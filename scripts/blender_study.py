"""Inspect a model or render matched reference views inside background Blender."""

import argparse
from fnmatch import fnmatchcase
import json
from pathlib import Path
import re
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preview_material import apply_figure_finish, choose_role, parse_roles
from face_shading import share_face_shading


AXES = {"+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0)}
UP = Vector((0, 0, 1))


def load_source(path):
    if path.suffix.lower() == ".blend":
        result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    elif path.suffix.lower() == ".fbx":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        # Match the export verifier. The legacy importer can split a single RGBA
        # map into two nodes, multiplying the base color by opacity twice.
        if "fbx_import" in dir(bpy.ops.wm):
            result = bpy.ops.wm.fbx_import(filepath=str(path), use_anim=False)
        else:
            result = bpy.ops.import_scene.fbx(filepath=str(path), use_anim=False, use_image_search=False)
    else:
        raise ValueError("Expected a .blend or .fbx source")
    if "FINISHED" not in result:
        raise RuntimeError("Could not load source")
    bpy.context.view_layer.update()


def infer_front(armatures):
    """Infer a cardinal front from a named pair of left and right limb bones."""
    votes = set()
    for arm in armatures:
        sides = {}
        for bone in arm.data.bones:
            name = re.sub(r"[^a-z0-9]+", " ", bone.name.lower()).split()
            for side, tokens in (("L", ("left", "l")), ("R", ("right", "r"))):
                if not any(t in name for t in tokens):
                    continue
                part = next((t for t in ("hand", "thigh", "foot", "clavicle") if t in name), None)
                if part:
                    sides[part, side] = arm.matrix_world @ bone.head_local
        for part in ("hand", "thigh", "foot", "clavicle"):
            if (part, "L") not in sides or (part, "R") not in sides:
                continue
            front = (sides[part, "L"] - sides[part, "R"]).cross(UP).normalized()
            score, axis = max((front.dot(Vector(v)), k) for k, v in AXES.items())
            if score >= 0.95:
                votes.add(axis)
    return votes.pop() if len(votes) == 1 else None


def measure(obj, graph):
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    try:
        bounds = [evaluated.matrix_world @ Vector(c) for c in evaluated.bound_box]
        weights = None
        arm = obj.find_armature()
        if arm:
            deform = {b.name for b in arm.data.bones if b.use_deform}
            groups = {g.index for g in obj.vertex_groups if g.name in deform}
            counts = [sum(1 for g in v.groups if g.group in groups and g.weight > 0)
                      for v in obj.data.vertices]
            weights = {"unweighted_source_vertices": counts.count(0),
                       "max_source_influences": max(counts, default=0)}
        return {"name": obj.name, "vertices": len(mesh.vertices),
                "triangles": sum(len(p.vertices) - 2 for p in mesh.polygons),
                "uv_layers": [uv.name for uv in mesh.uv_layers],
                "materials": [s.material.name if s.material else None for s in obj.material_slots],
                "bounds": [[func(coord) for coord in zip(*bounds)] for func in (min, max)],
                "weights": weights, "visible": obj.visible_get() and not obj.hide_render}
    finally:
        evaluated.to_mesh_clear()


def turnaround_landmarks(objects, graph, front):
    """Offer measurements only for a single recognizable game rig in the rendered pose."""
    rigs = {obj.find_armature() for obj in objects} - {None}
    if len(rigs) != 1:
        return None
    arm = rigs.pop().evaluated_get(graph)
    joint_names = {"shoulder": "UpperArm", "elbow": "Forearm", "wrist": "Hand",
                   "hip": "Thigh", "knee": "Calf", "ankle": "Foot"}
    joints = {}
    for key, name in joint_names.items():
        pair = [arm.pose.bones.get(f"Bip001 {side} {name}") for side in ("L", "R")]
        if not all(pair):
            return None
        joints[key] = [arm.matrix_world @ b.head for b in pair]
    axis = (joints["ankle"][0] + joints["ankle"][1]) * 0.5
    across = UP.cross(Vector(AXES[front]))
    foot, fingers, eyes, face, hair = [], [], [], [], []
    for obj in objects:
        ev = obj.evaluated_get(graph)
        mesh = ev.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
        try:
            groups = {g.index: g.name for g in ev.vertex_groups}
            slots = [slot.material.name.lower() if slot.material else "" for slot in ev.material_slots]
            points = [ev.matrix_world @ v.co for v in mesh.vertices]
            for v, point in zip(mesh.vertices, points):
                link = max(v.groups, key=lambda g: g.weight, default=None)
                if link is None or link.weight <= 0:
                    continue
                group = groups.get(link.group, "")
                if group.startswith(("Bip001 L Foot", "Bip001 R Foot", "Bip001 L Toe", "Bip001 R Toe")):
                    foot.append(point.z)
                elif group.startswith(("Bip001 L Finger", "Bip001 R Finger")):
                    fingers.append(point)
                elif group in {"Bip001 Xtra_eyeL", "Bip001 Xtra_eyeR"}:
                    eyes.append(point.z)
            for poly in mesh.polygons:
                if poly.material_index >= len(slots):
                    continue
                name = slots[poly.material_index]
                if name.endswith("_face"):
                    face.extend(points[i].z for i in poly.vertices)
                elif name.endswith("_hair"):
                    hair.extend(points[i] for i in poly.vertices)
        finally:
            ev.to_mesh_clear()
    if not foot or not face or not hair or not fingers or not eyes:
        return None
    floor = min(foot)
    chin = min(face) - floor
    band = chin * 0.08
    cap = [p.z - floor for p in hair if abs((p - axis).dot(across)) < band]
    if not cap:
        return None
    heights = {k: (a.z + b.z) * 0.5 - floor for k, (a, b) in joints.items()}
    sides = [p.dot(across) for p in fingers]
    if min(sides) >= axis.dot(across) or max(sides) <= axis.dot(across):
        return None
    heights.update(crown=max(cap), eyes=(min(eyes) + max(eyes)) * 0.5 - floor,
                   chin=chin, fingertips=min(p.z for p in fingers) - floor)
    return {"origin": [axis.x, axis.y, floor], "heights": heights,
            "span": max(sides) - min(sides),
            "joints": {k: [list(a), list(b)] for k, (a, b) in joints.items()},
            "method": "Estimated from the rendered pose. Axis at ankle midpoint. Sole and fingers "
                      "use dominant skin groups. Crown uses a central hair strip. Chin uses the "
                      "bottom of the face material. Eye height uses iris group bounds. "
                      "Check the overlay for ornaments, unusual poses and occlusion."}


def material_info(mat):
    images = []
    if mat and mat.node_tree:
        for node in mat.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image:
                im = node.image
                images.append({"name": im.name, "size": list(im.size),
                               "color_space": im.colorspace_settings.name})
    return {"name": mat.name, "images": images}


def make_preview_material(source, warnings):
    """Use a Principled color and opacity branch with switchable camera-space light."""
    mat = source.copy() if source else bpy.data.materials.new("Neutral preview")
    if not mat.node_tree:
        mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    outputs = [n for n in nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output]
    shader = None
    for output in outputs:
        surface = output.inputs["Surface"]
        if surface.is_linked and surface.links[0].from_node.type == "BSDF_PRINCIPLED":
            shader = surface.links[0].from_node
            break
    if shader is None:
        shader = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
        if source:
            warnings.append(f"{source.name}: complex shader, check preview color and alpha")
    for node in list(nodes):
        if node.type == "OUTPUT_MATERIAL":
            nodes.remove(node)
    output = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    alpha = None
    if shader and source and source.node_tree:
        color = shader.inputs["Base Color"]
        alpha = shader.inputs["Alpha"]
        if color.is_linked:
            origin = color.links[0].from_socket
            if origin.node.type == "TEX_IMAGE":
                img = origin.node.image
                if not img or min(img.size) <= 0:
                    warnings.append(f"{source.name}: missing base-color image")
            links.new(origin, emit.inputs["Color"])
        else:
            emit.inputs["Color"].default_value = color.default_value
    else:
        emit.inputs["Color"].default_value = mat.diffuse_color
        if source is None:
            warnings.append("A mesh has no material. Used neutral gray")
    surface = emit.outputs[0]
    if alpha and (alpha.is_linked or alpha.default_value < 1.0):
        mix = nodes.new("ShaderNodeMixShader")
        if alpha.is_linked:
            links.new(alpha.links[0].from_socket, mix.inputs[0])
        else:
            mix.inputs[0].default_value = alpha.default_value
        links.new(nodes.new("ShaderNodeBsdfTransparent").outputs[0], mix.inputs[1])
        links.new(surface, mix.inputs[2])
        surface = mix.outputs[0]
    links.new(surface, output.inputs["Surface"])
    normal = nodes.new("ShaderNodeNewGeometry").outputs["Normal"]
    transform = nodes.new("ShaderNodeVectorTransform")
    transform.vector_type = "NORMAL"
    transform.convert_from = "WORLD"
    transform.convert_to = "CAMERA"
    links.new(normal, transform.inputs[0])
    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = Vector((-0.42, 0.60, -0.68)).normalized()
    links.new(transform.outputs[0], dot.inputs[0])
    strength = nodes.new("ShaderNodeMath")
    strength.operation = "MULTIPLY_ADD"
    links.new(dot.outputs["Value"], strength.inputs[0])
    strength.inputs[1].default_value = 0.0
    strength.inputs[2].default_value = 1.0
    links.new(strength.outputs[0], emit.inputs["Strength"])
    return mat, emit, strength


def build_scene(objects, graph, width, samples, warnings):
    scene = bpy.data.scenes.new("Reference views")
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.cycles.transparent_max_bounces = 16
    scene.render.film_transparent = True
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = width // 3
    scene.render.resolution_y = width * 9 // 16
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.dither_intensity = 0
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    camera = bpy.data.objects.new("Reference camera", bpy.data.cameras.new("Orthographic"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.type = "ORTHO"
    cache, points = {}, []
    for obj in objects:
        ev = obj.evaluated_get(graph)
        mesh = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=graph)
        preview = bpy.data.objects.new(obj.name + " preview", mesh)
        preview["audit_source"] = obj.name
        preview.matrix_world = ev.matrix_world.copy()
        scene.collection.objects.link(preview)
        points.extend(ev.matrix_world @ vert.co for vert in mesh.vertices)
        slots = [s.material for s in ev.material_slots] or [None]
        for index, src in enumerate(slots):
            if src not in cache:
                cache[src] = make_preview_material(src, warnings)
            if index < len(mesh.materials):
                mesh.materials[index] = cache[src][0]
            else:
                mesh.materials.append(cache[src][0])
    if not points:
        raise ValueError("No visible geometry in the selection")
    lo, hi = (Vector([func(v) for v in zip(*points)]) for func in (min, max))
    previews = {src.name if src else "<unassigned>": val for src, val in cache.items()}
    return scene, previews, (lo + hi) * 0.5, hi - lo


def render_views(scene, previews, center, size, front, output, shading, roles, maps):
    camera = scene.camera
    ratio = scene.render.resolution_y / scene.render.resolution_x
    span = max(size.z, max(size.x, size.y) * ratio) * 1.12
    if span <= 0:
        raise ValueError("Empty bounds")
    camera.data.ortho_scale = span
    camera.data.clip_start = max(0.00001, span / 100)
    camera.data.clip_end = max(10, 10 * span)
    directions = {"front": front, "left": UP.cross(front), "back": -front}
    transforms = {}
    shared = False
    for mode in ("flat", "shaded"):
        if mode == "shaded":
            material_roles = {m: roles[k] for k, (m, _, _) in previews.items() if k in roles}
            shared = share_face_shading(scene, material_roles, max(size))
            for material, (mat, emit, strength) in previews.items():
                if shading == "figure":
                    apply_figure_finish(mat, emit, roles[material], max(size), shared, maps)
                else:
                    strength.inputs[1].default_value = 0.43
                    strength.inputs[2].default_value = 0.61
        (output / mode).mkdir()
        for name, direction in directions.items():
            camera.location = center + direction * (3 * span)
            camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
            scene.render.filepath = str(output / mode / f"{name}.png")
            result = bpy.ops.render.render(write_still=True, scene=scene.name)
            if "FINISHED" not in result:
                raise RuntimeError(f"Failed to render {mode}/{name}")
            transforms[name] = {"location": list(camera.location),
                                "rotation_euler": list(camera.rotation_euler)}
    return {"center": list(center), "ortho_scale": span, "views": transforms}, shared


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--inspect-only", action="store_true")
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--checks", type=Path)
    parser.add_argument("--targets", type=Path)
    parser.add_argument("--include", action="append", default=[])
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--front", choices=["auto", *AXES], default="auto")
    parser.add_argument("--width", type=int, default=3072)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--shading", choices=("figure", "simple", "game"), default="figure")
    parser.add_argument("--game-job", type=Path)
    parser.add_argument("--game-light", default="formation")
    parser.add_argument("--outline-width", type=float, default=1.0)
    parser.add_argument("--material", action="append", default=[])
    parser.add_argument("--hair-mask", type=Path)
    parser.add_argument("--hair-spec", type=Path)
    parser.add_argument("--body-mask", type=Path)
    parser.add_argument("--auto-map", action="append", default=[])
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.audit:
        args.inspect_only = True
    rules = parse_roles(args.material)
    src, out = args.source.resolve(strict=True), args.output.resolve()
    if args.width < 48 or args.width % 48 or args.samples < 1:
        raise ValueError("Width must be a positive multiple of 48 and samples must be positive")
    if out.exists():
        raise FileExistsError("Choose a new output directory")
    load_source(src)
    objects = list(bpy.context.view_layer.objects)
    graph = bpy.context.evaluated_depsgraph_get()
    meshes = [o for o in objects if o.type == "MESH"]
    arms = [o for o in objects if o.type == "ARMATURE"]
    materials = {s.material for o in meshes for s in o.material_slots if s.material}
    records = [measure(o, graph) for o in meshes]
    study_only = not args.include and bpy.context.scene.get("character_library", False)
    selected = [o for o, info in zip(meshes, records)
                if info["visible"] and info["triangles"]
                and (not study_only or o.get("group") == "Character")
                and (not args.include or any(fnmatchcase(o.name, p) for p in args.include))
                and not any(fnmatchcase(o.name, p) for p in args.exclude)]
    linked = {o.find_armature() for o in selected} - {None}
    axis = infer_front(linked or arms) if args.front == "auto" else args.front
    names = {obj.name for obj in selected}
    totals = {key: sum(r[key] for r in records if r["name"] in names)
              for key in ("vertices", "triangles")}
    totals["meshes"] = len(selected)
    report = {"source": src.name, "blender": bpy.app.version_string, "front": axis,
              "frame": bpy.context.scene.frame_current, "meshes": records,
              "materials": [material_info(m) for m in sorted(materials, key=lambda m: m.name)],
              "armatures": [{"name": a.name, "bones": len(a.data.bones)} for a in arms],
              "selected": [o.name for o in selected], "totals": totals, "warnings": []}
    if not args.inspect_only and not axis:
        raise ValueError("Could not infer front. Inspect the model and set --front=-Y or another axis")
    if (not args.inspect_only or args.audit) and not selected:
        raise ValueError("No visible mesh matches the selection")
    out.mkdir(parents=True)
    report["landmark_status"] = "unverified"
    if selected and axis:
        marks = turnaround_landmarks(selected, graph, axis)
        if marks:
            report["landmarks"] = marks
            report["landmark_status"] = "estimated"
    if args.audit:
        from model_audit import run
        run(args, selected, graph, report, build_scene)
    if args.shading == "game" and not args.inspect_only:
        from game_shader.scene import render
        render(args, report, selected, graph, Vector(AXES[axis]))
    elif not args.inspect_only:
        scene, previews, center, size = build_scene(selected, graph, args.width, args.samples,
                                                    report["warnings"])
        roles = {name: choose_role(name, rules) for name in previews} if args.shading == "figure" else {}
        maps = {}
        for key in ("hair_mask", "hair_spec", "body_mask"):
            path = getattr(args, key)
            if path:
                target = key.split("_")[0]
                if key in args.auto_map:
                    expected = f"{src.stem}_{target}".lower()
                    matches = [m for m, role in roles.items() if role == target]
                    if len(matches) != 1 or matches[0].lower() != expected:
                        report["warnings"].append(f"Skipped {key}. No unique material name match")
                        continue
                if target not in roles.values():
                    raise ValueError(f"No matching material for {key} in figure mode")
                image = bpy.data.images.load(str(path.resolve(strict=True)), check_existing=False)
                image.colorspace_settings.name = "Non-Color"
                image.alpha_mode = "CHANNEL_PACKED"
                maps[key] = image
        report["shading"] = {"style": args.shading, "material_roles": roles, "samples": args.samples,
                             "automatic_maps": sorted(set(args.auto_map).intersection(maps)),
                             "maps": {key: getattr(args, key).name for key in maps}}
        camera, shared = render_views(scene, previews, center, size, Vector(AXES[axis]), out,
                                      args.shading, roles, maps)
        report["camera"] = camera
        report["shading"]["shared_face_shading"] = shared
    (out / "study.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("RESULT", json.dumps({"meshes": len(meshes), "selected": len(selected),
                                "front": axis, "warnings": report["warnings"]}))


if __name__ == "__main__":
    main()
