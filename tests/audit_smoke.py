"""Exercise the read-only Blender audit with synthetic split seams and hair anchors."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fixture(folder):
    import bpy
    import numpy as np

    sys.path.insert(0, str(ROOT / "scripts"))
    from model_audit import Mesh, join, selectors
    from model_audit.distance import measure
    from model_audit.mesh import components, position_ids

    def distance(a, b):
        return measure(np.array([a], float), np.array([b], float))["gap"]

    # The closest features lie inside two edges. Vertex samples alone would miss them.
    face = [(0, 0, 0), (2, 0, 0), (1, 1, 0)]
    assert distance(face, [(1, -1, 1), (1, 1, 1), (1, -1, 2)]) == 1
    assert distance(face, [(1, -1, -1), (1, -1, 1), (1, .5, .2)]) == 0
    assert distance(face, [(1, .5, 0)] * 3) == 0
    assert distance(face, [(3, 0, 0)] * 3) == 1
    assert distance(face, [(1, -1, 0), (1, .1, 0), (2, -2, 0)]) == 0
    assert distance(face, [(1, -1, 3), (1, 1, 3), (1, -1, 2)]) > 2
    assert distance(face, [(1, -1, 1), (1, 1, 1), (1, 1, 1)]) == 1
    assert len(components({0: [(1, 2)], 1: [(2, 3)]})) == 2
    assert position_ids([(0, 0, 0), (.9, 0, 0), (1.8, 0, 0)], 1) == [0, 0, 2]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.object.armature_add(enter_editmode=True)
    arm = bpy.context.object
    arm.name = "Fixture"
    arm.data.edit_bones[0].name = "Head"
    extra = arm.data.edit_bones.new("Neck")
    extra.head, extra.tail = (0, 0, -1), (0, 0, 0)
    bpy.ops.object.mode_set(mode="OBJECT")

    mesh = bpy.data.meshes.new("Collar")
    mesh.from_pydata([(0, 0, 0), (0, 0, 1), (-1, 0, 0),
                      (0, 0, 0), (0, 0, 1), (1, 0, 0)], [], [(0, 1, 2), (4, 3, 5)])
    obj = bpy.data.objects.new("Collar", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = (3, 1, -.5)
    obj.parent = arm
    for i, name in enumerate(("Face", "Trim")):
        mesh.materials.append(bpy.data.materials.new(name))
        mesh.polygons[i].material_index = i
    obj.modifiers.new("Skin", "ARMATURE").object = arm
    for name in ("Head", "Neck"):
        group = obj.vertex_groups.new(name=name)
        group.add([0, 1, 2, 3, 4], .5, "REPLACE")
    obj.vertex_groups["Neck"].add([4], .3, "REPLACE")
    obj.vertex_groups["Head"].add([4], .7, "REPLACE")
    obj.vertex_groups.new(name="Selection").add([5], 1, "REPLACE")
    mesh.uv_layers.new(name="Design")
    for name, pos, scale in (("Support", (0, 0, 0), (1, 1, 1)),
                             ("Loose", (.3, 0, 0), (.1, .1, 2)),
                             ("Buried", (.1, 0, -1), (.1, .1, 1.5)),
                             ("Hidden", (5, 0, 0), (1, 1, 1))):
        bpy.ops.mesh.primitive_cube_add(location=pos)
        o = bpy.context.object
        o.name = name
        o.scale = scale
        o.data.materials.append(bpy.data.materials.new(name))
        o.hide_render = name == "Hidden"
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    meshes = {"Collar": Mesh(obj, graph, 1e-6)}
    regions = selectors(meshes, {"left": {"object": "Collar", "material": "Face"},
                                 "right": {"object": "Collar", "material": "Trim"}})
    assert join(regions, {"a": "left", "b": "right", "expect": "seam", "edges": 1,
                          "max_weight_delta": .25}, 1e-6)["status"] == "consistent"
    for bad in ({"component": -1}, {"material": "Missing"}, {"box": [[9, 9, 9], [10, 10, 10]]}):
        try:
            selectors(meshes, {"part": {"object": "Collar", **bad}})
        except ValueError:
            continue
        raise AssertionError(bad)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "sample.blend"))
    bpy.ops.export_scene.fbx(filepath=str(folder / "sample.fbx"), bake_anim=False)
    print("RESULT", "Synthetic geometry checks passed")


def run(blender):
    with tempfile.TemporaryDirectory() as root:
        folder = Path(root)
        subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code",
                        "1", "-P", str(Path(__file__).resolve()), "--", root], check=True)
        data = {
            "parts": {"cap": {"object": "Support"}, "strand": {"object": "Loose"},
                      "lock": {"object": "Buried"}, "a": {"object": "Collar", "material": "Face"},
                      "b": {"object": "Collar", "material": "Trim"},
                      "corner": {"object": "Support", "box": [[-.5, -.5, .9], [.5, .5, 1.2]]}},
            "joins": {"seam": {"a": "a", "b": "b", "expect": "seam", "max_weight_delta": .01},
                      "bad": {"a": "strand", "b": "cap", "expect": "anchor", "axis": "+Z", "depth": .5},
                      "good": {"a": "lock", "b": "cap", "expect": "anchor", "axis": "+Z", "depth": .5},
                      "open": {"a": "strand", "b": "a", "expect": "anchor", "axis": "+Z", "depth": .5},
                      "space": {"a": "a", "b": "cap", "expect": "gap"}},
            "landmarks": {"sole": "cap", "crown": "strand", "eyes": "a", "chin": "b"},
            "poses": {"pivot": {"rigs": {"Fixture": {"Neck": {"rotation_euler": [0, 0, .25]}}},
                                "joins": ["seam"]}},
            "views": {"front": {"parts": ["cap", "strand", "lock"], "center": [0, 0, 0],
                                "span": 6, "direction": "-Y", "framing": "full", "cull": True}}}
        config = folder / "checks.json"
        config.write_text(json.dumps(data), encoding="utf-8")
        targets = folder / "targets.json"
        targets.write_text(json.dumps({"front": "-Y", "landmarks": {
            "heights": {"crown": 3, "chin": .6, "eyes": 1, "wrist": 1.6}}}), encoding="utf-8")
        source = folder / "sample.blend"
        digest = hashlib.sha256(source.read_bytes()).digest()
        command = [sys.executable, str(ROOT / "scripts" / "prep.py"), "audit"]
        flags = ["--blender", blender, "--front=-Y", "--checks", str(config), "--targets", str(targets)]
        out = folder / "reference"
        def run_checked(args):
            result = subprocess.run(args, capture_output=True, text=True, errors="replace", check=False)
            if result.returncode:
                print(result.stdout, result.stderr)
                result.check_returncode()
        run_checked([*command, str(source), str(out), *flags])
        info = json.loads((out / "audit.json").read_text(encoding="utf-8"))
        notes = (out / "review.md").read_text(encoding="utf-8")
        assert "Acceptance remains open" in notes and "pivot / seam" in notes and "wrist" in notes
        assert "Hidden" not in info["selected"] and info["totals"]["meshes"] == 4
        assert info["coverage"]["conflicts"] == ["seam", "bad"]
        assert info["coverage"]["unverified"] == ["open"]
        assert info["coverage"]["motion"] == "probed"
        assert info["coverage"]["acceptance"] == "not_assessed"
        assert info["measurements"]["unverified"] == ["wrist"]
        assert abs(info["measurements"]["comparison"]["chin"]["delta"] + .1) < 1e-6
        assert info["parts"]["corner"]["triangles"] == 2
        region = info["meshes"]["Collar"]
        assert region["topology"]["index_islands"] == 2 and region["topology"]["position_islands"] == 1
        assert region["render_uv"] == "Design" and region["weights"]["unweighted"] == 1
        seam = info["joins"]["seam"]["seam"]
        assert seam["shared_index_edges"] == 0 and seam["position_edges"] == 1
        assert abs(seam["worst_weight_difference"]["delta"] - .2) < 1e-6
        assert info["joins"]["space"]["status"] == "consistent"
        assert info["joins"]["bad"]["surface"]["gap"] == 0
        assert info["joins"]["bad"]["anchor"]["inside"] == 0
        assert info["joins"]["good"]["anchor"]["inside"] == 4
        assert info["joins"]["good"]["status"] == "consistent"
        assert info["poses"]["pivot"]["joins"]["seam"]["seam"]["position_edges"] == 0
        assert info["poses"]["pivot"]["max_vertex_displacement"] > .05
        assert info["coverage"]["pose_conflicts"] == ["pivot/seam"]
        assert info["poses"]["pivot"]["restored"]
        other = folder / "candidate"
        conflict = subprocess.run([*command, str(source), str(other), *flags, "--reference", str(out),
                                   "--fail-on-conflict"], capture_output=True, text=True,
                                  errors="replace", check=False)
        assert conflict.returncode == 2, conflict.stdout + conflict.stderr
        check = json.loads((other / "audit.json").read_text(encoding="utf-8"))
        diff = check["views"]["front"]["comparison"]
        assert diff["candidate_only_pixels"] == diff["reference_only_pixels"] == 0
        for name in ("flat.png", "clay.png", "wire.png", "section.json", "section.png",
                     "plate.png", "silhouette.png", "comparison.png"):
            assert (other / "view-01" / name).is_file(), name
        assert hashlib.sha256(source.read_bytes()).digest() == digest
        fbx = folder / "sample.fbx"
        before = hashlib.sha256(fbx.read_bytes()).digest()
        run_checked([*command, str(fbx), str(folder / "import"), "--blender", blender,
                     "--include", "Support"])
        report = json.loads((folder / "import" / "audit.json").read_text(encoding="utf-8"))
        assert report["selected"] == ["Support"] and report["coverage"]["joins"] == "untested"
        assert hashlib.sha256(fbx.read_bytes()).digest() == before
        config.write_text('{"parts":{"bad":{"object":"Missing"}}}', encoding="utf-8")
        failed = folder / "invalid"
        result = subprocess.run([*command, str(source), str(failed), *flags],
                                capture_output=True, text=True, errors="replace", check=False)
        assert result.returncode != 0 and "missing from the selection" in result.stdout + result.stderr
        assert not failed.exists()
    print("Read-only model audit checks passed.")


if __name__ == "__main__":
    if "--" in sys.argv:
        fixture(Path(sys.argv[-1]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--blender", default="blender")
        run(parser.parse_args().blender)
