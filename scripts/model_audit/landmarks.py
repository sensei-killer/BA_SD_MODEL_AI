"""Measure a private landmark map or compare a compatible game rig with its targets."""

import numpy as np

from . import AXES, digest, fields, load, mapping, positive, select

JOINTS = ("shoulder", "elbow", "wrist", "hip", "knee", "ankle")


def collect(parts, selected, graph, spec, front):
    fields(spec, ("sole", "crown", "chin", "eyes", "fingertips", "joints"), "landmarks")

    def points(key):
        return np.vstack([r.points for r in select(parts, spec.get(key), key)])

    floor = float(points("sole")[:, 2].min())
    result = {"method": "Explicit part bounds and posed joint origins", "selectors": spec,
              "sole_z": floor, "heights": {}, "joints": {}}
    heights = result["heights"]
    for name in ("crown", "chin", "eyes", "fingertips"):
        if name not in spec:
            continue
        p = points(name)
        low, high = p[:, 2].min(), p[:, 2].max()
        z = {"crown": high, "chin": low, "eyes": .5 * (low + high), "fingertips": low}[name]
        heights[name] = float(z - floor)
        if name == "fingertips" and front:
            across = np.cross(AXES["+Z"], AXES[front])
            result["span"] = float(np.ptp(p @ across))
    requested = mapping(spec, "joints")
    fields(requested, JOINTS, "joint names")
    if requested:
        arms = {o.find_armature() for o in selected} - {None}
        if len(arms) != 1:
            raise ValueError("Select meshes using one rig to measure paired joints")
        arm = arms.pop().evaluated_get(graph)
        for key, names in requested.items():
            if (not isinstance(names, list) or len(names) != 2 or names[0] == names[1]
                    or any(not isinstance(n, str) or n not in arm.pose.bones for n in names)):
                raise ValueError(f"{key}: supply exact left and right bone names")
            pair = [list(arm.matrix_world @ arm.pose.bones[n].head) for n in names]
            heights[key] = .5 * (pair[0][2] + pair[1][2]) - floor
            result["joints"][key] = pair
    return result


def landmarks(parts, selected, graph, spec, study, target_path):
    actual = study.get("landmarks")
    if spec is not None:
        actual = collect(parts, selected, graph, spec, study["front"])
    out = {"actual": actual, "comparison": {}, "unverified": [],
           "coverage": "estimated" if actual else "untested"}
    values = dict(actual["heights"]) if actual else {}
    if actual and "span" in actual:
        values["span"] = actual["span"]
    if "crown" in values and "chin" in values:
        if not 0 < values["chin"] < values["crown"]:
            raise ValueError("Check the sole, crown and chin selectors")
        out["heads"] = values["crown"] / (values["crown"] - values["chin"])
    if not target_path:
        return out
    data = load(target_path)
    if not study["front"] or data.get("front") != study["front"]:
        raise ValueError("Confirm the target orientation and set --front to match the model")
    goal = data.get("landmarks", {})
    expected = dict(mapping(goal, "heights"))
    if "span" in goal:
        expected["span"] = goal["span"]
    crown = positive(expected.get("crown"), "Target crown")
    out["targets_sha256"] = digest(target_path)
    for key, target in expected.items():
        positive(target, key)
        if key not in values:
            out["unverified"].append(key)
            continue
        value = values[key]
        row = {"target": target, "actual": value, "delta": value - target}
        if values.get("crown", 0) > 0:
            row["proportion_diff_pp"] = 100 * (value / values["crown"] - target / crown)
        out["comparison"][key] = row
    if out["comparison"]:
        out["coverage"] = "partial" if out["unverified"] else "measured"
    return out
