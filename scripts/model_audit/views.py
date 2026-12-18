"""Matched unlit, clay, triangulated wire and section views on disposable meshes."""

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import AXES, fields, positive, select

SIZE = 640
PALETTE = ((0.33, 0.68, 0.75), (0.94, 0.51, 0.22), (0.64, 0.55, 0.89), (0.89, 0.32, 0.41))


def vector(value, label):
    if (not isinstance(value, list) or len(value) != 3
            or any(type(x) not in (float, int) for x in value) or not np.isfinite(value).all()):
        raise ValueError(f"{label}: supply three finite world coordinates")
    return np.array(value, dtype=float)


def unit(value):
    if isinstance(value, str) and value in AXES:
        return AXES[value]
    v = vector(value, "direction")
    return v / positive(float(np.linalg.norm(v)), "Direction length")


def basis(spec):
    direction = unit(spec.get("direction"))
    up = unit(spec.get("up", "+Z"))
    right = np.cross(up, direction)
    if np.linalg.norm(right) < 1e-6:
        raise ValueError("Supply a nonparallel up vector for this view")
    right /= np.linalg.norm(right)
    return np.array([right, np.cross(direction, right), direction])


def section(triangles, center, axes):
    """Cut in the image plane at the chosen landmark. Keep world-unit offsets."""
    p = (triangles - center) @ axes.T
    side = p[:, :, 2] > 0
    i, j = np.where(side != np.roll(side, 1, axis=1))
    a, b = p[i, j], p[i, j - 1]
    t = a[:, 2] / (a[:, 2] - b[:, 2])
    lines = (a + (b - a) * t[:, None])[:, :2].reshape(-1, 2, 2)
    lines = lines[np.any(lines[:, 0] != lines[:, 1], axis=1)]
    return lines.tolist()


def finish_material(color, cull, light):
    mat = bpy.data.materials.new("Audit surface")
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    geo = nodes.new("ShaderNodeNewGeometry")
    shade = nodes.new("ShaderNodeVectorMath")
    shade.operation = "DOT_PRODUCT"
    links.new(geo.outputs["True Normal"], shade.inputs[0])
    shade.inputs[1].default_value = light
    energy = nodes.new("ShaderNodeMath")
    energy.operation = "MULTIPLY_ADD"
    links.new(shade.outputs["Value"], energy.inputs[0])
    energy.inputs[1].default_value = .46
    energy.inputs[2].default_value = .58
    wire = nodes.new("ShaderNodeWireframe")
    wire.use_pixel_size = True
    wire.inputs["Size"].default_value = 1.1
    paint = nodes.new("ShaderNodeMixRGB")
    links.new(wire.outputs[0], paint.inputs[0])
    paint.inputs[1].default_value = (*color, 1)
    paint.inputs[2].default_value = (.035, .065, .10, 1)
    emit = nodes.new("ShaderNodeEmission")
    links.new(energy.outputs[0], emit.inputs["Strength"])
    emit.inputs["Color"].default_value = (.78, .81, .84, 1)
    surface = emit.outputs[0]
    if cull:
        mix = nodes.new("ShaderNodeMixShader")
        links.new(geo.outputs["Backfacing"], mix.inputs[0])
        links.new(surface, mix.inputs[1])
        links.new(nodes.new("ShaderNodeBsdfTransparent").outputs[0], mix.inputs[2])
        surface = mix.outputs[0]
    links.new(surface, nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    return mat, paint, emit


def draw(index, spec, parts, selected, graph, output, scene_builder):
    fields(spec, ("parts", "center", "span", "direction", "up", "cull", "framing"), "view")
    framing = spec.get("framing", "detail")
    if framing not in ("detail", "full"):
        raise ValueError("Choose detail or full framing")
    names = spec.get("parts")
    if isinstance(names, str):
        names = [names]
    chosen = select(parts, names, "view parts")
    center = vector(spec.get("center"), "view center")
    axes = basis(spec)
    span = positive(spec.get("span"), "View span")
    cull = spec.get("cull", False)
    if type(cull) is not bool:
        raise ValueError("Use a Boolean cull setting")
    warnings = []
    targets = {}
    for i, r in enumerate(chosen):
        faces = targets.setdefault(r.mesh.name, {})
        if faces.keys() & set(r.faces):
            raise ValueError("A view includes the same faces twice")
        faces.update(dict.fromkeys(r.faces, i))
    sources = [o for o in selected if o.name in targets]
    scene, _, _, _ = scene_builder(sources, graph, SIZE * 3, 4, warnings)
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    camera = scene.camera
    far = max(float(np.abs((r.points - center) @ axes[2]).max()) for r in chosen) + span
    camera.location = Vector(center + axes[2] * far)
    camera.rotation_euler = Matrix(axes.T.tolist()).to_euler()
    camera.data.ortho_scale = span
    camera.data.clip_start = min(span * .01, .01)
    camera.data.clip_end = 2 * far + span
    objects = {o["audit_source"]: o for o in scene.objects if o.type == "MESH"}
    if set(objects) != set(targets):
        raise ValueError("Unexpected objects in the temporary study scene")
    colors = {}
    for src in sources:
        obj = objects[src.name]
        mesh = obj.data
        faces = targets[src.name]
        if len(mesh.polygons) != len(next(r.mesh.faces for r in chosen if r.mesh.name == src.name)):
            raise ValueError("The evaluated mesh changed between selection and preview")
        # Keep original UV corners for the unlit pass. Tag the retained polygons by part.
        work = bmesh.new()
        try:
            work.from_mesh(mesh)
            layer = work.faces.layers.int.new("audit_part")
            for face in work.faces:
                if face.index in faces:
                    face[layer] = faces[face.index]
            bmesh.ops.delete(work, geom=[f for f in work.faces if f.index not in faces], context="FACES")
            work.to_mesh(mesh)
            colors[obj] = [row.value for row in mesh.attributes[layer.name].data]
        finally:
            work.free()
    folder = output / f"view-{index + 1:02}"
    folder.mkdir()

    def render(mode):
        scene.render.filepath = str(folder / f"{mode}.png")
        if "FINISHED" not in bpy.ops.render.render(write_still=True, scene=scene.name):
            raise RuntimeError(f"Could not render the {mode} inspection")

    if not warnings:
        render("flat")
    light = Vector(axes.T @ np.array([-.45, .65, .85])).normalized()
    shaders = [finish_material(PALETTE[i % len(PALETTE)], cull, light) for i in range(len(chosen))]
    for obj, ids in colors.items():
        obj.data.materials.clear()
        for mat, _, _ in shaders:
            obj.data.materials.append(mat)
        for face, i in zip(obj.data.polygons, ids):
            face.material_index = i
    render("clay")
    for mat, paint, emit in shaders:
        mat.node_tree.links.new(paint.outputs[0], emit.inputs["Color"])
    render("wire")
    cuts = [section(r.triangles, center, axes) for r in chosen]
    return {"camera": {"span": span, "axes": axes.tolist(), "center": center.tolist(), "size": SIZE,
                       "framing": framing,
                       "cull": cull}, "parts": names, "warnings": warnings, "directory": folder.name,
            "section": cuts}
