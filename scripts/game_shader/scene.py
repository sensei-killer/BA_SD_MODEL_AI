"""Apply validated material rows in a disposable Blender process and save a render copy."""

from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import LIGHTS, ROLES, character, filtering, materials, outline, wants_outline
from .graph import wire

WORLD = Matrix(((-1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
UP = Vector((0, 0, 1))


def source_transform(record):
    transform = WORLD.copy()
    for position, rotation, scale in record["transform"]:
        transform @= Matrix.LocRotScale(Vector(position), Quaternion(rotation).normalized(), Vector(scale))
    return transform


def geometry(obj, record):
    if not record:
        return None
    mesh = obj.data
    if (obj.get("source") != record["source"] or len(mesh.vertices) != record["vertices"]
            or len(mesh.polygons) != record["triangles"]):
        raise ValueError(f"{obj.name}: geometry does not match the source renderer")
    matrix = source_transform(record)
    if "directions" in record:
        if len(record["directions"]) != len(mesh.vertices):
            raise ValueError(f"{obj.name}: OL vertex count mismatch")
        normal = matrix.to_3x3().inverted().transposed()
        directions = mesh.attributes.new(outline.AXIS, "FLOAT_VECTOR", "POINT")
        for data, vec in zip(directions.data, record["directions"], strict=True):
            data.vector = (normal @ Vector(vec)).normalized()
    if record.get("rootBind"):
        bind = matrix @ Matrix(record["rootBind"]).inverted()
        return {"Axis " + c: list(v.normalized()) for c, v in zip("XYZ", bind.to_3x3().col)}
    return None


def outline_weights(mesh, layer):
    if not layer or outline.WEIGHT in mesh.attributes:
        return
    src = mesh.color_attributes[layer]
    if src.domain not in ("POINT", "CORNER"):
        raise ValueError(f"{layer}: use a point or corner color layer")
    data = [v.color[3] for v in src.data]
    target = mesh.attributes.new(outline.WEIGHT, "FLOAT", src.domain)
    target.data.foreach_set("value", data)


def layer_names(mesh, row):
    active = next((uv.name for uv in mesh.uv_layers if uv.active_render), "")
    uv = row.get("uv", active)
    color = mesh.color_attributes.active_color
    layer = row.get("vertexColor", color.name if color else "")
    if row["textures"] and (not uv or uv not in mesh.uv_layers):
        raise ValueError(f"{row['name']}: missing render UV layer {uv!r} on {mesh.name}")
    if layer and layer not in mesh.color_attributes:
        raise ValueError(f"{row['name']}: missing color layer {layer!r} on {mesh.name}")
    return uv, layer


def static_atlas(material):
    if material.node_tree:
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED" and node.inputs["Base Color"].is_linked:
                tex = node.inputs["Base Color"].links[0].from_node
                if tex.type == "TEX_IMAGE" and tex.image and tex.image.packed_file:
                    return tex.image
    return None


def expression(slot, face, cache, warnings):
    """Shade the exporter's static atlas only when the face is unambiguous."""
    source = slot.material
    image = static_atlas(source)
    if not image or not face:
        warnings.append(f"{source.name}: no unique face or packed expression atlas. Kept static display")
        return None
    key = source, face["material"]
    if key not in cache:
        mat = face["material"].copy()
        mat.name = "Static | " + source.name
        mat["preview_only"] = True
        mat["source_material"] = source.name
        # This is a copy of a direct, unfiltered face graph. Use a separate image datablock.
        img = image.copy()
        img.alpha_mode = "CHANNEL_PACKED"
        img.colorspace_settings.name = "sRGB"
        img["source_space"] = "sRGB"
        if not img.packed_file:
            img.pack()
        tex = mat.node_tree.nodes["_MainTex"]
        tex.image = img
        tex.label = "Static expression atlas"
        tex.interpolation = "Linear"
        tex.extension = "EXTEND"
        wire(mat.node_tree, mat.node_tree.nodes["Base UV"].outputs[0], tex.inputs["Vector"])
        mat.node_tree.nodes["Character shader"].label = "Face lighting / static preview"
        mat.use_backface_culling = source.use_backface_culling
        cache[key] = mat
    slot.material = cache[key]
    return cache[key]


def bind(objects, table, preset, width, warnings):
    rows = table["materials"]
    geom = materials.read(table["geometry"]) if table.get("geometry") else {}
    stages = materials.read(Path(__file__).with_name("stages.json"))
    character.build(stages)
    character.GRAPH["Lighting"].nodes["Preset"].outputs[0].default_value = LIGHTS.index(preset)
    vertex_group = materials.interpolator()
    pool, cache, atlases, assigned, pending, unassigned = {}, {}, {}, {}, [], []
    selected = {s.material.name for o in objects for s in o.material_slots if s.material}
    unmapped = selected - set(rows) - set(table["excluded"])
    if unmapped:
        raise ValueError(f"Map or explicitly exclude every selected material: {sorted(unmapped)}")
    if not selected.intersection(rows):
        raise ValueError("No selected material matches a game shader row")
    for obj in objects:
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        record = geom.get(obj.name)
        if geom and not record:
            raise ValueError(f"No shader geometry record for {obj.name}")
        axes = geometry(obj, record)
        chosen = []
        for slot in obj.material_slots:
            if not slot.material:
                raise ValueError(f"{obj.name}: an empty material slot must be resolved before rendering")
            name = slot.material.name
            if name in table["expressions"]:
                pending.append((obj, slot, name))
                continue
            if name not in rows:
                unassigned.append(name)
                continue
            row = rows[name]
            uv, layer = layer_names(obj.data, row)
            basis = row.get("axes") or table.get("axes") or axes
            if ROLES[row["shader"]] not in ("Hair", "Face"):
                basis = None
            elif not basis:
                warnings.append(f"{name}: using the default renderer axes. Verify the local directions")
                basis = character.AXES
            key = (name, uv, layer, tuple(tuple(basis[k]) for k in character.AXES) if basis else None)
            if key not in cache:
                images = {k: materials.load_tex(info, table["base"], pool) for k,info in row["textures"].items()}
                mat = materials.bind_material(row, images, character.PREFIX + name, uv, layer, basis)
                mat["source_material"] = name
                cache[key] = {"material":mat,"row":row,"base":images.get("_MainTex"),"uv":uv,
                              "vertexColor":layer, "axes":basis}
            slot.material = cache[key]["material"]
            chosen.append(cache[key])
        assigned[obj] = chosen
    for obj, slot, name in pending:
        local_faces = [b for b in assigned[obj] if b["row"]["shader"] == "C-Face"]
        faces = local_faces or [b for b in cache.values() if b["row"]["shader"] == "C-Face"]
        face = faces[0] if len(faces) == 1 and faces[0]["uv"] in obj.data.uv_layers else None
        if not expression(slot, face, atlases, warnings):
            unassigned.append(name)
    for mat in [b["material"] for b in cache.values()] + list(atlases.values()):
        filtering.apply(mat, list(materials.NAMES))
        materials.cycles_culling(mat)
    ink = outline.ink_material()
    materials.cycles_culling(ink)
    bindings = []
    for obj, chosen in assigned.items():
        if any(ROLES[b["row"]["shader"]] not in ("Halo", "Brow") for b in chosen) or any(
                slot.material and slot.material.get("preview_only") for slot in obj.material_slots):
            mod = obj.modifiers.new(character.PREFIX + "Vertex stage", "NODES")
            mod.node_group = vertex_group
        outlined = [b for b in chosen if wants_outline(b["row"]) and width]
        if outlined:
            weights = {b["vertexColor"] for b in outlined}
            if len(weights) > 1 and outline.WEIGHT not in obj.data.attributes:
                raise ValueError(f"{obj.name}: choose one outline weight layer or provide {outline.WEIGHT}")
            outline_weights(obj.data, outlined[0]["vertexColor"])
        lines = outline.projected_shell(obj, chosen, ink, width, warnings)
        method = geom.get(obj.name, {}).get("correspondence")
        if lines and not method:
            method = "attribute" if outline.AXIS in obj.data.attributes else "normal"
        bindings.append({"mesh": obj.name, "outline": lines, "directions": method if lines else None,
                         "materials": [{"name": b["row"]["name"], "shader": b["row"]["shader"],
                                        "alphaMode": b["material"]["alpha_mode"], "uv": b["uv"],
                                        "vertexColor": b["vertexColor"], "axes": b["axes"],
                                        "depthWrite": bool(b["material"]["depth_write"]),
                                        "cull": b["material"]["cull_mode"]} for b in chosen]})
    return {"style": "game", "version": "1.0", "lighting": preset, "outlineWidth": width,
            "bindings": bindings, "tableHash": table["tableHash"], "images": len(pool),
            "staticExpressions": sorted({key[0].name for key in atlases}),
            "staticMaterials": sorted(set(unassigned)), "unusedRows": sorted(set(rows) - selected)}


def configure(scene, width, samples):
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.eevee.use_raytracing = False
    scene.render.resolution_x = width // 3
    scene.render.resolution_y = width * 9 // 16
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
    scene.render.use_compositing = scene.render.use_sequencer = False
    scene.render.use_border = scene.render.use_motion_blur = False
    scene.render.use_multiview = False
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.dither_intensity = 0
    scene.render.filter_size = 0.01 if samples == 1 else 1.02
    scene.display_settings.display_device = "sRGB"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1
    scene.view_settings.use_curve_mapping = False
    scene.render.filepath = "//renders/"
    scene["reference"] = "BA Game 1.0 | Static reference lighting. Check study.json for exceptions."
    scene["shader"] = "BA Game 1.0"


def cameras(scene, points, front):
    lo, hi = (Vector([f(v) for v in zip(*points)]) for f in (min, max))
    center, size = (lo + hi) * 0.5, hi - lo
    aspect = scene.render.resolution_y / scene.render.resolution_x
    span = max(size.z, max(size.x, size.y) * aspect) * 1.12
    if span <= 0:
        raise ValueError("Empty game render bounds")
    left = UP.cross(front)
    diagonal = (front + 0.7 * left + 0.12 * UP).normalized()
    views = {}
    group = bpy.data.collections.new("BA Game | Cameras")
    scene.collection.children.link(group)
    for name, direction in (("front",front),("left",left),("back",-front),("three-quarter",diagonal)):
        data = bpy.data.cameras.new(name.title())
        obj = bpy.data.objects.new(character.PREFIX + name.title(), data)
        group.objects.link(obj)
        obj.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
        data.clip_start = max(0.00001, span / 100)
        data.clip_end = max(10, 25 * span)
        if name == "three-quarter":
            data.type = "PERSP"
            data.sensor_fit = "VERTICAL"
            data.sensor_height = 24
            data.lens = 108
            inv = obj.rotation_euler.to_matrix().transposed()
            local = [inv @ (p - center) for p in points]
            distance = max(q.z + 2.24 * data.lens * max(abs(q.x)*aspect,abs(q.y)) / data.sensor_height
                           for q in local)
        else:
            data.type = "ORTHO"
            data.ortho_scale = span
            distance = 3 * span
        obj.location = center + direction * distance
        views[name] = {"object": obj.name, "location": list(obj.location), "type": data.type,
                       "rotation_euler": list(obj.rotation_euler)}
    scene.camera = bpy.data.objects[views["three-quarter"]["object"]]
    return {"center": list(center), "ortho_scale": span, "views": views}


def verify_copy(path, selected, report):
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False):
        raise ValueError("Could not reopen the game render copy")
    scene = bpy.context.scene
    if not scene.camera or scene.camera.name != report["camera"]["views"]["three-quarter"]["object"]:
        raise ValueError("The game camera did not survive reopening")
    for name in selected:
        obj = bpy.data.objects[name]
        if obj.hide_render:
            raise ValueError(f"{name} is hidden on reopen")
        count = next(r for r in report["meshes"] if r["name"] == name)
        if count["weights"] is not None and not obj.find_armature():
            raise ValueError(f"Lost the rig on {name}")
    groups = [t for t in bpy.data.node_groups if t.name.startswith(("BA Game |", "BA Image |", "BA Sampler |"))]
    for tree in groups:
        if any(not link.is_valid for link in tree.links):
            raise ValueError(f"Invalid link in {tree.name}")
    embedded = [im for im in bpy.data.images if im.name.startswith("BA | ") and im.users]
    if len(embedded) < report["shading"]["images"] or any(
            not img.packed_file or not img.filepath.startswith("//") or min(img.size) <= 0 for img in embedded):
        raise ValueError("Missing packed game image after reopening")
    report["shading"]["reopened"] = True
    return scene


def render(args, report, objects, graph, front):
    table = materials.read(args.game_job)
    scene = bpy.context.scene
    warnings = report["warnings"]
    warnings.extend(table["warnings"])
    points = []
    # The file is only saved to the private job. Never alter the imported source on disk.
    for obj in objects:
        ev = obj.evaluated_get(graph)
        mesh = ev.to_mesh()
        try:
            points.extend(ev.matrix_world @ v.co for v in mesh.vertices)
        finally:
            ev.to_mesh_clear()
    for obj in scene.objects:
        if obj not in objects and obj.type not in ("ARMATURE", "CAMERA"):
            obj.hide_render = True
    configure(scene, args.width, args.samples)
    report["camera"] = cameras(scene, points, front)
    report["shading"] = bind(objects, table, args.game_light, args.outline_width, warnings)
    report["shading"]["samples"] = args.samples
    bpy.context.view_layer.update()
    output = args.output / "game.blend"
    bpy.context.preferences.filepaths.save_version = 0
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(output), relative_remap=False):
        raise ValueError("Unable to save game render copy")
    scene = verify_copy(output, report["selected"], report)
    folder = args.output / "angles"
    folder.mkdir()
    for name, info in report["camera"]["views"].items():
        scene.camera = bpy.data.objects[info["object"]]
        scene.render.filepath = str(folder / (name + ".png"))
        bpy.context.view_layer.update()
        if "FINISHED" not in bpy.ops.render.render(write_still=True, scene=scene.name):
            raise RuntimeError(f"Could not render {name}")
