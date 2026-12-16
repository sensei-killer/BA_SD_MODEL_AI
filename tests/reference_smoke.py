"""Exercise the Blender importer on one synthetic skinned triangle and a rigid marker."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "import_reference.py"
IDENTITY = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
ROOT = [[0, 0, 0], [1, 0, 0, 0], [1, 1, 1]]
TIP = [[0, 1, 0], [1, 0, 0, 0], [1, 1, 1]]
PART = {
    "name": "Sample_Body", "transform": [ROOT],
    "vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
    "normals": [[0, 0, 1, 0]] * 3, "triangles": [[[0, 1, 2]]],
    "uv": {"UV0": [[0, 0], [1, 0], [0, 1]]},
    "materials": [{"name": "Sample_Body", "maps": {"base": "sample.png"},
                   "scale": [1, 1], "offset": [0, 0]}],
}
CHECK = """
import bpy
from mathutils import Vector
mesh = bpy.data.objects["Sample_Body"]
rig = mesh.find_armature()
assert rig and rig.data.bones["Tip"].parent.name == "Root"
assert (rig.data.bones["Tip"].head_local - Vector((0, 0, 1))).length < 1e-6
assert tuple(mesh.data.vertices[1].co) == (-1, 0, 0)
assert tuple(mesh.data.polygons[0].vertices) == (2, 1, 0)
assert tuple(mesh.data.uv_layers.active.data[0].uv) == (0, 1)
assert mesh.data.corner_normals[0].vector.y < -0.999
assert mesh.vertex_groups["Tip"].weight(1) == 0.25
marker = bpy.data.objects["Sample_Halo"]
assert not marker.modifiers and marker.data.vertices[0].co.z == 1
image = bpy.data.images["sample.png"]
assert image.packed_file and image.filepath == "//sample.png"
assert image.packed_files[0].filepath == image.filepath and min(image.size) == 8
assert len(bpy.data.materials) == 1
rig.pose.bones["Tip"].location.x = 0.2
bpy.context.view_layer.update()
deformed = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
assert (deformed.vertices[2].co - mesh.data.vertices[2].co).length > 0.19
assert (deformed.vertices[0].co - mesh.data.vertices[0].co).length < 1e-6
print("RESULT", "Portable reference and deformation checks passed")
"""


def run(blender):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        stage = folder / "reference"
        stage.mkdir()
        Image.new("RGB", (8, 8), "orange").save(stage / "sample.png")
        body = dict(PART, bones=["Root", "Tip"], bind=[IDENTITY, [IDENTITY[0], [0, 1, 0, -1],
                                                                  *IDENTITY[2:]]],
                    indices=[[0, 1]] * 3, weights=[[1, 0], [0.75, 0.25], [0, 1]])
        marker = dict(PART, name="Sample_Halo", bones=[], transform=[ROOT, TIP])
        data = {"key": "sample", "meshes": [body, marker],
                "bones": {"Root": {"parent": None, "transform": [ROOT]},
                          "Tip": {"parent": "Root", "transform": [ROOT, TIP]}}}
        payload = folder / "mesh.json"
        payload.write_text(json.dumps(data), encoding="utf-8")
        check = folder / "check.py"
        check.write_text(CHECK, encoding="utf-8")
        start = [blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1"]
        subprocess.run([*start, "-P", str(SCRIPT), "--", str(payload), str(stage)], check=True)
        copy = folder / "isolated.blend"
        shutil.copyfile(stage / "sample.blend", copy)
        subprocess.run([*start, str(copy), "-P", str(check)], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default="blender")
    run(parser.parse_args().blender)
