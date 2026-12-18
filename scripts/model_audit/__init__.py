"""Local Blender diagnostics. A measurement is never an acceptance decision."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .distance import measure, root_measure
from .mesh import Mesh, Region, bounds, seam

AXES = {sign + name: np.eye(3)[i] * factor for i, name in enumerate("XYZ")
        for sign, factor in (("+", 1), ("-", -1))}


def fields(data, allowed, where):
    if not isinstance(data, dict) or data.keys() - set(allowed):
        raise ValueError(f"Check {where}. Expected keys from {', '.join(allowed)}")


def positive(value, label):
    if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be a positive finite number")
    return value


def mapping(data, key):
    if not isinstance(data, dict):
        raise TypeError(f"Expected a JSON object containing {key}")
    items = data.get(key, {})
    if not isinstance(items, dict) or any(not name.strip() for name in items):
        raise ValueError(f"Use nonempty names in {key}")
    return items


def selectors(meshes, descriptions):
    result = {}
    for name, desc in descriptions.items():
        fields(desc, ("object", "material", "component", "box"), name)
        obj = desc.get("object")
        if not isinstance(obj, str) or obj not in meshes:
            raise ValueError(f"{name}: object {obj!r} is missing from the selection")
        if "material" in desc and not isinstance(desc["material"], str):
            raise ValueError(f"{name}: supply an exact material name")
        surface = meshes[obj].surface(desc.get("material"))
        if "component" in desc:
            i = desc["component"]
            if type(i) is not int or not 0 <= i < len(surface.groups):
                raise ValueError(f"{name}: no such component. Check the current inventory")
            surface = surface.groups[i]
        if "box" in desc:
            box = np.asarray(desc["box"])
            if (box.shape != (2, 3) or box.dtype.kind not in "ifu" or not np.isfinite(box).all()
                    or not (box[0] < box[1]).all()):
                raise ValueError(f"{name}: supply lower and upper world XYZ corners in box")
            mesh = surface.mesh
            centers = np.array([mesh.points[list(mesh.faces[f])].mean(axis=0) for f in surface.faces])
            keep = ((centers >= box[0]) & (centers <= box[1])).all(axis=1)
            if not keep.any():
                raise ValueError(f"{name}: no polygon centers inside the requested box")
            surface = Region(mesh, np.asarray(surface.faces)[keep].tolist())
        result[name] = surface
    return result


def select(parts, names, label):
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, list) or not names or any(not isinstance(n, str) or n not in parts for n in names):
        raise ValueError(f"{label}: use one or more names from parts")
    if len(set(names)) != len(names):
        raise ValueError(f"{label}: repeated part")
    return [parts[name] for name in names]


def join(parts, spec, epsilon):
    fields(spec, ("a", "b", "expect", "axis", "depth", "edges", "max_weight_delta"), "join")
    if not all(isinstance(spec.get(k), str) for k in ("a", "b")):
        raise ValueError("A join needs two part names, a and b")
    a, b = select(parts, [spec["a"], spec["b"]], "join")
    if a.mesh is b.mesh and set(a.faces).intersection(b.faces):
        raise ValueError("Join regions share polygons. Select distinct surfaces")
    expect = spec.get("expect", "observe")
    if expect not in ("observe", "contact", "seam", "anchor", "gap"):
        raise ValueError(f"Unknown join expectation {expect!r}")
    if expect != "anchor" and ("axis" in spec or "depth" in spec):
        raise ValueError("Axis and depth apply only to an anchor")
    if expect != "seam" and ("edges" in spec or "max_weight_delta" in spec):
        raise ValueError("Edge and weight limits apply only to a seam")
    surface = measure(a.triangles, b.triangles)
    edges = seam(a, b, epsilon)
    result = {"request": spec, "surface": surface, "seam": edges, "status": "observed"}
    touching = surface["gap"] <= epsilon
    if expect in ("contact", "gap"):
        result["status"] = "consistent" if touching == (expect == "contact") else "conflict"
    elif expect == "seam":
        count = spec.get("edges")
        if "edges" in spec and (type(count) is not int or count < 1):
            raise ValueError("A seam edge count must be a positive integer")
        limit = spec.get("max_weight_delta")
        if "max_weight_delta" in spec and (type(limit) not in (float, int) or not 0 <= limit <= 1):
            raise ValueError("max_weight_delta must be between 0 and 1")
        delta = edges["worst_weight_difference"]
        if not edges["position_edges"] or (count and edges["position_edges"] != count):
            result["status"] = "conflict"
        elif limit is not None and not delta:
            result["status"] = "unverified"
        elif limit is not None and delta["delta"] > limit:
            result["status"] = "conflict"
        else:
            result["status"] = "consistent"
    elif expect == "anchor":
        if not isinstance(spec.get("axis"), str) or spec["axis"] not in AXES:
            raise ValueError("Anchor axis must point toward the root along +X, -X, +Y, -Y, +Z or -Z")
        if len(a.groups) != 1:
            raise ValueError("Choose one connected component for each anchor")
        depth = positive(spec.get("depth"), "Anchor depth")
        axis = AXES[spec["axis"]]
        if depth >= float(np.ptp(a.points @ axis)):
            raise ValueError("Anchor depth must isolate one end of the part")
        root = root_measure(a, b, axis, depth, epsilon)
        result["anchor"] = root
        if root["inside"] == len(root["cap_vertices"]):
            result["status"] = "consistent"
        elif root["inside"] == 0 and root["region"]["gap"] > epsilon:
            result["status"] = "conflict"
        else:
            result["status"] = "unverified"
    return result


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path):
    def unique(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError(f"Duplicate key {key!r} in {path.name}")
            data[key] = value
        return data

    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def run(args, selected, graph, study, build_scene):
    from .landmarks import landmarks
    from .views import draw

    checks = load(args.checks) if args.checks else {}
    fields(checks, ("epsilon", "parts", "joins", "landmarks", "poses", "views"), "audit request")
    eps = positive(checks.get("epsilon", 1e-6), "Position tolerance")
    meshes = {obj.name: Mesh(obj, graph, eps) for obj in selected}
    specs = mapping(checks, "parts")
    parts = selectors(meshes, specs)
    checks_by_name = mapping(checks, "joins")
    joins = {name: join(parts, spec, eps) for name, spec in checks_by_name.items()}
    pose_config = mapping(checks, "poses")
    report = {
        "schema": 1, "source": study["source"], "sha256": digest(args.source),
        "blender": study["blender"], "frame": study["frame"], "front": study["front"],
        "space": "World coordinates in Blender units, evaluated at the saved frame",
        "epsilon": eps, "selected": study["selected"], "totals": study["totals"],
        "meshes": {name: mesh.describe() for name, mesh in meshes.items()},
        "parts": {name: {"selector": specs[name], "bounds": bounds(s.points),
                         "triangles": len(s.tri), "topology": s.topology()} for name, s in parts.items()},
        "joins": joins,
        "measurements": landmarks(parts, selected, graph, checks.get("landmarks"), study, args.targets),
        "poses": {}, "views": {}, "warnings": [],
    }
    if args.checks:
        report["checks_sha256"] = digest(args.checks)
    for i, (name, spec) in enumerate(mapping(checks, "views").items()):
        report["views"][name] = draw(i, spec, parts, selected, graph, args.output, build_scene)
    if pose_config:
        from .poses import probe
        for name, spec in pose_config.items():
            report["poses"][name] = probe(name, spec, selected, meshes, parts, checks_by_name, eps)
    pose_errors = []
    pose_warnings = []
    for name, pose in report["poses"].items():
        for key, item in pose["joins"].items():
            if item["status"] == "conflict":
                pose_errors.append(f"{name}/{key}")
            if item["max_vertex_displacement"] <= eps:
                pose_warnings.append(f"{name}/{key}: neither selected surface moved beyond epsilon")
    report["coverage"] = {
        "joins": "measured" if report["joins"] else "untested",
        "conflicts": [k for k, v in report["joins"].items() if v["status"] == "conflict"],
        "unverified": [k for k, v in report["joins"].items() if v["status"] == "unverified"],
        "visual_review": "pending" if report["views"] else "untested",
        "motion": "probed" if pose_config else "untested", "pose_conflicts": pose_errors,
        "pose_warnings": pose_warnings,
        "pose_unverified": [f"{pose}/{key}" for pose, result in report["poses"].items()
                            for key, value in result["joins"].items() if value["status"] == "unverified"],
        "acceptance": "not_assessed",
    }
    if not parts and not report["measurements"]["comparison"]:
        report["warnings"].append("Inventory only. No local parts were identified.")
    path = Path(args.output) / "audit.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
