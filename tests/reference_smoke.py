"""Exercise the Blender importer on one synthetic skinned triangle and a rigid marker."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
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
        for mode in ("character", "full"):
            run_library(folder, start, data, blender, mode)


def run_library(folder, start, data, blender, mode):
    stage = folder / mode
    base, extra = "textures/Character/sample.png", "textures/Effects/extra.png"
    images = [base, extra] if mode == "full" else [base]
    for name in images:
        (stage / name).parent.mkdir(parents=True)
        Image.new("RGBA", (8, 8), "orange").save(stage / name)
    body, marker = data["meshes"]
    mat = dict(PART["materials"][0], source="demo:1", slots={}, maps={"base": base})
    effect = dict(mat, name="Glow", source="demo:2", maps={"_Extra": extra})
    body.update(materials=[mat], group="Character", source="demo:3")
    marker.update(materials=[mat], group="Attachments", source="demo:4")
    hidden = dict(marker, group="Effects", name="Sample_FX", source="demo:5", uv={}, materials=[None])
    data = dict(data, archive=True, mode=mode, images=images, materials=[mat], meshes=[body, marker])
    if mode == "full":
        data["materials"].append(effect)
        data["meshes"].append(hidden)
    payload = folder / f"{mode}.json"
    payload.write_text(json.dumps(data), encoding="utf-8")
    subprocess.run([*start, "-P", str(SCRIPT), "--", str(payload), str(stage)], check=True)
    report = json.loads((stage / "fbx.json").read_text(encoding="utf-8"))
    assert report["reimported"] and set(report["meshes"]) == {"Sample_Body", "Sample_Halo"}
    assert report["base_images"] == ["sample.png"] and (stage / "sample.fbx").stat().st_size > 0
    copy = folder / f"{mode}.blend"
    shutil.copyfile(stage / "sample.blend", copy)
    check = folder / f"{mode}_check.py"
    check.write_text("""
import bpy
import sys
full = sys.argv[-1] == "full"
assert len(bpy.data.meshes) == (3 if full else 2)
assert bpy.data.objects["Sample_Halo"].visible_get()
assert all(img.packed_file for img in bpy.data.images)
if full:
    assert not bpy.data.objects["Sample_FX"].visible_get()
    assert bpy.data.materials["Glow"].use_fake_user
    assert len(bpy.data.images) == 2
else:
    assert set(bpy.data.collections.keys()) == {"Character", "Attachments"}
    assert set(bpy.data.objects.keys()) == {"sample", "Sample_Body", "Sample_Halo"}
    assert list(bpy.data.materials.keys()) == ["Sample_Body"]
    assert list(bpy.data.images.keys()) == ["sample.png"]
    assert not bpy.data.materials[0].use_fake_user and not bpy.data.images[0].use_fake_user
print("RESULT", sys.argv[-1], "standalone checks passed")
""", encoding="utf-8")
    subprocess.run([*start, str(copy), "-P", str(check), "--", mode], check=True)
    for label, options, expected in [("default", [], {"Sample_Body"}),
                                     ("visible", ["--include", "*"], {"Sample_Body", "Sample_Halo"})]:
        dest = folder / f"{mode}_{label}"
        subprocess.run([sys.executable, str(SCRIPT.with_name("prep.py")), "study", str(copy), str(dest),
                        "--inspect-only", "--blender", blender, *options], check=True)
        result = json.loads((dest / "study.json").read_text(encoding="utf-8"))
        assert set(result["selected"]) == expected and len(result["meshes"]) == len(data["meshes"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default="blender")
    run(parser.parse_args().blender)
