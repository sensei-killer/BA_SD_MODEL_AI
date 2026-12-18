"""Probe local pose channels on an in-memory scene, then verify restoration."""

import bpy
import numpy as np

from . import fields, join, mapping
from .mesh import Mesh, Region
from .views import vector


def displacement(mesh, reference):
    if mesh.faces != reference.faces or mesh.points.shape != reference.points.shape:
        raise ValueError(f"Pose changed topology on {mesh.name}. Inspect separately")
    return np.linalg.norm(mesh.points - reference.points, axis=1)


def probe(name, spec, selected, meshes, parts, checks, epsilon):
    fields(spec, ("rigs", "joins"), f"pose {name}")
    changes = mapping(spec, "rigs")
    if not changes or any(not isinstance(bones, dict) or not bones for bones in changes.values()):
        raise ValueError(f"Pose {name}: select a rig and at least one bone")
    joins = spec.get("joins", list(checks))
    if (not isinstance(joins, list) or not joins or any(not isinstance(key, str) or key not in checks for key in joins)
            or len(set(joins)) != len(joins)):
        raise ValueError(f"Pose {name}: joins must name requested checks")
    if any(checks[k].get("expect") == "anchor" for k in joins):
        raise ValueError("Anchor axes refer to the saved frame. Probe a separate contact or seam in motion")
    rigs = {arm.name: arm for obj in selected if (arm := obj.find_armature())}
    restore = []
    try:
        for rig_name, bones in changes.items():
            arm = rigs.get(rig_name)
            if not arm:
                raise ValueError(f"Pose {name}: rig {rig_name!r} is not bound to selected meshes. Found {list(rigs)}")
            for bone_name, values in bones.items():
                fields(values, ("rotation_euler", "location"), f"{name}/{rig_name}/{bone_name}")
                if not values or bone_name not in arm.pose.bones:
                    raise ValueError(f"Pose {name}: check bone {bone_name!r}")
                bone = arm.pose.bones[bone_name]
                restore.append((bone, bone.rotation_mode, bone.rotation_euler.copy(), bone.rotation_quaternion.copy(),
                                bone.rotation_axis_angle[:], bone.location.copy()))
                if "rotation_euler" in values:
                    bone.rotation_mode = "XYZ"
                    bone.rotation_euler = vector(values["rotation_euler"], "rotation_euler")
                if "location" in values:
                    bone.location = vector(values["location"], "location")
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        changed = {obj.name: Mesh(obj, graph, epsilon) for obj in selected}
        distances = {k: displacement(v, meshes[k]) for k, v in changed.items()}
        # Track the original polygons even if coincident seams separate or a part leaves its box.
        posed_parts = {k: Region(changed[r.mesh.name], r.faces) for k, r in parts.items()}
        posed = {}
        for key in joins:
            request = checks[key]
            result = join(posed_parts, request, epsilon)
            regions = (parts[request["a"]], parts[request["b"]])
            result["max_vertex_displacement"] = max(float(distances[r.mesh.name][r.indices].max())
                                                    for r in regions)
            posed[key] = result
        output = {"rigs": changes, "joins": posed,
                  "max_vertex_displacement": max(float(v.max()) for v in distances.values())}
    finally:
        for bone, mode, euler, quaternion, axisangle, location in reversed(restore):
            bone.rotation_mode = mode
            bone.rotation_euler = euler
            bone.rotation_quaternion = quaternion
            bone.rotation_axis_angle = axisangle
            bone.location = location
        bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    output["reset_error"] = 0.0
    for obj in selected:
        recovered = Mesh(obj, graph, epsilon)
        error = float(displacement(recovered, meshes[obj.name]).max())
        if error > epsilon:
            raise RuntimeError(f"Pose {name} did not restore the vertices on {obj.name}")
        output["reset_error"] = max(output["reset_error"], error)
    output["restored"] = True
    return output
