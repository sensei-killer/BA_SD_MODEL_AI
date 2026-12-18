"""Take a read-only snapshot of the evaluated mesh. Keep authored polygon edges."""

from collections import Counter, defaultdict
from functools import cached_property
from itertools import product
from math import dist, floor

import numpy as np


def bounds(points):
    return [points.min(axis=0).tolist(), points.max(axis=0).tolist()]


def edge_key(a, b):
    return (a, b) if a < b else (b, a)


def cells(point, epsilon):
    center = tuple(floor(x / epsilon) for x in point)
    yield center
    for step in product((-1, 0, 1), repeat=3):
        if step != (0, 0, 0):
            yield tuple(a + b for a, b in zip(center, step))


def position_ids(coords, epsilon):
    """Assign a representative within epsilon. Never chain a series of small gaps."""
    grid = defaultdict(list)
    result = []
    for index, point in enumerate(coords):
        match = next((i for cell in cells(point, epsilon) for i in grid.get(cell, ())
                      if dist(coords[i], point) <= epsilon), None)
        if match is None:
            grid[next(cells(point, epsilon))].append(index)
            match = index
        result.append(match)
    return result


def components(edges):
    """A shared corner alone does not join two faces."""
    parent = {i: i for i in edges}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner = {}
    for i, row in edges.items():
        for a, b in row:
            if a != b:
                other = owner.setdefault(edge_key(a, b), i)
                parent[root(i)] = root(other)
    groups = defaultdict(list)
    for i in edges:
        groups[root(i)].append(i)
    return list(groups.values())


class Mesh:
    def __init__(self, obj, graph, epsilon):
        self.name = obj.name
        self.epsilon = epsilon
        ev = obj.evaluated_get(graph)
        mesh = ev.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
        try:
            mesh.calc_loop_triangles()
            self.points = np.array([tuple(ev.matrix_world @ v.co) for v in mesh.vertices])
            if not np.isfinite(self.points).all():
                raise ValueError(f"Nonfinite world coordinates on {obj.name}")
            self.faces = [tuple(p.vertices) for p in mesh.polygons]
            self.edges = [tuple(zip(p, p[1:] + p[:1])) for p in self.faces]
            self.tris = [[] for _ in self.faces]
            for tri in mesh.loop_triangles:
                self.tris[tri.polygon_index].append(tuple(tri.vertices))
            self.slots = [s.material.name if s.material else None for s in ev.material_slots]
            self.material_ids = [p.material_index for p in mesh.polygons]
            self.uv = next((layer.name for layer in mesh.uv_layers if layer.active_render), None)
            self.loose_edges = sum(e.is_loose for e in mesh.edges)
            self.loose_vertices = len(mesh.vertices) - len({i for e in mesh.edges for i in e.vertices})
            self.modifiers = [m.type for m in obj.modifiers if m.show_viewport]
            arm = obj.find_armature()
            self.rig = arm.name if arm else None
            self.weights = None
            if arm:
                deform = {bone.name for bone in arm.data.bones if bone.use_deform}
                names = {g.index: g.name for g in ev.vertex_groups if g.name in deform}
                self.weights = [{names[g.group]: g.weight for g in v.groups
                                 if g.group in names and g.weight > 0} for v in mesh.vertices]
        finally:
            ev.to_mesh_clear()
        self.pos = position_ids(self.points.tolist(), epsilon)
        self.surfaces = {}

    def surface(self, material=None):
        if material not in self.surfaces:
            if material is None:
                faces = list(range(len(self.faces)))
            else:
                slots = {i for i, name in enumerate(self.slots) if name == material}
                faces = [i for i, slot in enumerate(self.material_ids) if slot in slots]
            if not faces:
                raise ValueError(f"No faces on {self.name} for material {material!r}")
            self.surfaces[material] = Region(self, faces)
        return self.surfaces[material]

    def describe(self):
        surface = self.surface()
        weights = None
        if self.weights is not None:
            totals = [sum(row.values()) for row in self.weights]
            weights = {
                "unweighted": totals.count(0),
                "max_influences": max(map(len, self.weights)),
                "max_nonzero_sum_error": max((abs(1 - x) for x in totals if x), default=None),
            }
        materials = {self.slots[i] for i in self.material_ids if i < len(self.slots) and self.slots[i]}
        return {
            "vertices": len(self.points), "polygons": len(self.faces), "triangles": len(surface.tri),
            "rig": self.rig, "weights": weights, "render_uv": self.uv, "modifiers": self.modifiers,
            "loose_edges": self.loose_edges, "loose_vertices": self.loose_vertices,
            "unassigned_faces": sum(i >= len(self.slots) or not self.slots[i] for i in self.material_ids),
            "topology": surface.topology(),
            "components": surface.inventory(),
            "materials": {name: self.surface(name).inventory() for name in sorted(materials)},
        }


class Region:
    def __init__(self, mesh, faces):
        self.mesh = mesh
        self.faces = faces

    @cached_property
    def indices(self):
        return sorted({i for f in self.faces for i in self.mesh.faces[f]})

    @cached_property
    def points(self):
        return self.mesh.points[self.indices]

    @cached_property
    def tri(self):
        return np.array([t for f in self.faces for t in self.mesh.tris[f]], dtype=int)

    @cached_property
    def triangles(self):
        return self.mesh.points[self.tri]

    @cached_property
    def original(self):
        return {i: self.mesh.edges[i] for i in self.faces}

    @cached_property
    def matched(self):
        pos = self.mesh.pos
        return {i: tuple((pos[a], pos[b]) for a, b in row) for i, row in self.original.items()}

    @cached_property
    def groups(self):
        groups = components(self.matched)
        if len(groups) == 1:
            return [self]
        return sorted((Region(self.mesh, group) for group in groups),
                      key=lambda region: (-len(region.tri), region.faces[0]))

    def inventory(self):
        return [{"component": i, "triangles": len(r.tri), "bounds": bounds(r.points),
                 "first_polygon": r.faces[0]} for i, r in enumerate(self.groups)]

    def topology(self):
        edges = Counter(e for row in self.matched.values() for e in row)
        pairs = Counter(edge_key(*e) for row in self.matched.values() for e in row)
        raw = Counter(edge_key(*e) for row in self.original.values() for e in row)
        a, b, c = self.triangles.transpose(1, 0, 2)
        areas = np.linalg.norm(np.cross(b - a, c - a), axis=1) * .5
        return {
            "index_islands": len(components(self.original)), "position_islands": len(self.groups),
            "index_boundary_edges": sum(n == 1 for n in raw.values()),
            "position_boundary_edges": sum(n == 1 for n in pairs.values()),
            "overused_edges": sum(n > 2 for n in pairs.values()),
            "inconsistent_winding": sum(n == 2 and edges[a, b] != 1 for (a, b), n in pairs.items()),
            "collapsed_edges": sum(n for (a, b), n in pairs.items() if a == b),
            "zero_area_triangles": int(np.count_nonzero(areas == 0)),
            "triangle_area_min_median_max": [float(areas.min()), float(np.median(areas)), float(areas.max())],
        }


def seam(left, right, epsilon):
    """Compare whole edges directly in world space, then compare every matched endpoint."""
    a, b = left.mesh, right.mesh
    lhs = {edge_key(*e) for row in left.original.values() for e in row}
    rhs = {edge_key(*e) for row in right.original.values() for e in row}
    grid = defaultdict(list)
    for j in right.indices:
        grid[next(cells(b.points[j], epsilon))].append(j)
    near = {i: [j for cell in cells(a.points[i], epsilon) for j in grid.get(cell, ())
                if dist(a.points[i], b.points[j]) <= epsilon] for i in left.indices}
    matches = set()
    endpoints = set()
    for i, k in lhs:
        if not near[i] or not near[k] or dist(a.points[i], a.points[k]) <= epsilon:
            continue
        for j, l in product(near[i], near[k]):
            if edge_key(j, l) in rhs and dist(b.points[j], b.points[l]) > epsilon:
                matches.add(edge_key(a.pos[i], a.pos[k]))
                endpoints.update(((i, j), (k, l)))
    worst = None
    if endpoints and a.rig and a.rig == b.rig:
        deltas = []
        for i, j in sorted(endpoints):
            u, v = a.weights[i], b.weights[j]
            if not u or not v:
                break
            deltas.extend((abs(u.get(bone, 0) - v.get(bone, 0)), bone, i, j)
                          for bone in u.keys() | v.keys())
        else:
            value, bone, i, j = max(deltas)
            worst = {"delta": value, "bone": bone, "vertices": [i, j]}
    return {
        "shared_index_edges": len(lhs & rhs) if a is b else 0,
        "position_edges": len(matches), "endpoint_pairs": len(endpoints),
        "worst_weight_difference": worst,
    }
