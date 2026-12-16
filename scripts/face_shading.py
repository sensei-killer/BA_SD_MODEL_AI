"""Share shading between a face and nearby expression decals in the preview scene."""

from math import cos, pi, sin, sqrt

from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform


NORMAL = "study_face_normal"
VISIBILITY = "study_face_visibility"


def hemisphere(count=96):
    """Deterministic cosine-weighted directions around local Z."""
    step = pi * (3.0 - sqrt(5.0))
    for i in range(count):
        r = sqrt((i + 0.5) / count)
        yield Vector((r * cos(i * step), r * sin(i * step), sqrt(1 - r * r)))


def share_face_shading(scene, roles, span):
    """Project decal shading onto the closest face without moving a single vertex."""
    if not {"face", "expression"}.issubset(set(roles.values())):
        return False
    if sum(len(obj.data.vertices) for obj in scene.objects if obj.type == "MESH") > 500000:
        return False
    positions, faces, blockers, surfaces = [], [], [], []
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        mesh = obj.data
        if NORMAL in mesh.attributes or VISIBILITY in mesh.attributes:
            return False
        matrix = obj.matrix_world
        axis = matrix.to_3x3().inverted_safe().transposed()
        start = len(positions)
        positions.extend(matrix @ v.co for v in mesh.vertices)
        kinds = [roles.get(m, "matte") for m in mesh.materials]
        mesh.calc_loop_triangles()
        for tri in mesh.loop_triangles:
            kind = kinds[tri.material_index]
            ids = tuple(start + i for i in tri.vertices)
            if kind == "face":
                faces.append(ids)
            elif kind not in {"expression", "detail"}:
                blockers.append(ids)
        if {"face", "expression"}.intersection(kinds):
            surfaces.append((mesh, start, axis, kinds))
    # Keep the preview bounded for dense sculpts. Native shading is the fallback.
    if not faces or len(faces) > 40000 or sum(len(m.vertices) for m, *_ in surfaces) > 80000:
        return False
    face_tree = BVHTree.FromPolygons(positions, faces, all_triangles=True)
    surrounding = BVHTree.FromPolygons(positions, blockers, all_triangles=True) if blockers else None
    directions = tuple(hemisphere())
    up = Vector((0, 0, 1))
    values = {}

    def sample(index, normal):
        point = positions[index]
        rotation = up.rotation_difference(normal)
        occlusion = 0.0
        if surrounding:
            for local in directions:
                distance = surrounding.ray_cast(point, rotation @ local, span * 0.067)[3]
                if distance is not None:
                    occlusion += 1.0 - 0.56 * distance / (span * 0.067)
        return normal, 1.0 - occlusion / len(directions)

    for mesh, start, axis, kinds in surfaces:
        for poly in mesh.polygons:
            if kinds[poly.material_index] == "face":
                for i in poly.vertices:
                    key = start + i
                    if key not in values:
                        values[key] = sample(key, (axis @ mesh.vertices[i].normal).normalized())

    for mesh, start, axis, kinds in surfaces:
        mesh.attributes.new(NORMAL, "FLOAT_VECTOR", "POINT")
        mesh.attributes.new(VISIBILITY, "FLOAT", "POINT")
        normals, visibility = mesh.attributes[NORMAL], mesh.attributes[VISIBILITY]
        for poly in mesh.polygons:
            if kinds[poly.material_index] != "expression":
                continue
            for i in poly.vertices:
                key = start + i
                if key in values:
                    continue
                normal = (axis @ mesh.vertices[i].normal).normalized()
                pt, _, index, _ = face_tree.find_nearest(positions[key], span * 0.0025)
                if index is not None:
                    ids = faces[index]
                    weights = barycentric_transform(pt, *(positions[j] for j in ids),
                                                    Vector((1, 0, 0)), Vector((0, 1, 0)), up)
                    projected = sum((values[j][0] * w for j, w in zip(ids, weights)), Vector()).normalized()
                    if normal.dot(projected) > 0.8:
                        values[key] = projected, sum(values[j][1] * w for j, w in zip(ids, weights))
                        continue
                values[key] = sample(key, normal)
        for i in range(len(mesh.vertices)):
            if start + i in values:
                normal, light = values[start + i]
                normals.data[i].vector = normal
                visibility.data[i].value = light
    return True
