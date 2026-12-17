"""Exercise the Blender pipeline on a temporary asset without any game files."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = """
import bpy
import sys
from pathlib import Path

bpy.ops.wm.read_factory_settings(use_empty=True)
folder = Path(sys.argv[-1])
for name, position, color in [
    ("Main", (0, 0, 0), (0.65, 0.15, 0.04, 1)),
    ("Marker", (0.75, -0.6, 0.45), (0.02, 0.14, 0.77, 1)),
    ("Extra", (-9, 5, 1), (0.2, 0.8, 0.1, 1)),
]:
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12,
                                        radius=1.0 if name == "Main" else 0.36,
                                        location=position)
    obj = bpy.context.object
    obj.name = name
    mat = bpy.data.materials.new({"Main": "fixture_Hair", "Marker": "fixture_Body"}.get(name, name))
    node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    node.inputs["Base Color"].default_value = color
    obj.data.materials.append(mat)
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "fixture.blend"))
bpy.ops.export_scene.fbx(filepath=str(folder / "fixture.fbx"), bake_anim=False)
print("RESULT", len(bpy.data.meshes))

# Check the landmark reader on an offset synthetic rig without saving any game assets.
sys.path.insert(0, sys.argv[-2])
from blender_study import turnaround_landmarks

bpy.ops.object.armature_add(enter_editmode=True, location=(1, 2, 3))
rig = bpy.context.object
for side, sign in (("L", 1), ("R", -1)):
    for key, z in (("Foot", .1), ("Calf", .4), ("Thigh", .7), ("Hand", .9),
                   ("Forearm", 1.0), ("UpperArm", 1.2)):
        bone = rig.data.edit_bones.new(f"Bip001 {side} {key}")
        bone.head = (.12 * sign, 0, z)
        bone.tail = (.12 * sign, 0, z + .08)
bpy.ops.object.mode_set(mode="OBJECT")
mesh = bpy.data.meshes.new("Landmark fixture")
mesh.from_pydata([(-.1, 0, 0), (.1, 0, 0), (-.6, 0, .8), (.6, 0, .8),
                  (-.1, 0, 1.5), (.1, 0, 1.5), (0, 0, 1.3),
                  (0, 0, 2), (.4, 0, 2.2), (-.2, 0, 1.8)], [],
                 [(0, 1, 3, 2), (4, 5, 6), (7, 8, 9)])
obj = bpy.data.objects.new("Landmark fixture", mesh)
bpy.context.scene.collection.objects.link(obj)
obj.parent = rig
obj.modifiers.new(name="Skin", type="ARMATURE").object = rig
for i, suffix in enumerate(("Body", "Face", "Hair")):
    mesh.materials.append(bpy.data.materials.new("Guide_" + suffix))
    mesh.polygons[i].material_index = i
for i, name in enumerate(("R Foot", "L Foot", "R Finger0", "L Finger0", "Xtra_eyeR", "Xtra_eyeL")):
    obj.vertex_groups.new(name="Bip001 " + name).add([i], 1, "REPLACE")
bpy.context.view_layer.update()
marks = turnaround_landmarks([obj], bpy.context.evaluated_depsgraph_get(), "-Y")
assert marks is not None
assert all(abs(a - b) < 1e-5 for a, b in zip(marks["origin"], (1, 2, 3)))
assert abs(marks["span"] - 1.2) < 1e-5
for key, value in (("crown", 2), ("eyes", 1.5), ("chin", 1.3), ("knee", .4), ("fingertips", .8)):
    assert abs(marks["heights"][key] - value) < 1e-5, key
obj.vertex_groups.clear()
bpy.context.view_layer.update()
assert turnaround_landmarks([obj], bpy.context.evaluated_depsgraph_get(), "-Y") is None
"""


def run(blender):
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        script = folder / "make_fixture.py"
        script.write_text(FIXTURE, encoding="utf-8")
        subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec",
                        "--python-exit-code", "1", "-P", str(script), "--",
                        str(ROOT / "scripts"), str(folder)], check=True)
        for component in ("Hair", "Body"):
            stem = folder / f"fixture_{component}"
            Image.new("RGB", (64, 64), "gray").save(stem.with_suffix(".png"))
            mask = Image.new("RGBA", (64, 64), (0, 0, 0, 51))
            mask.paste((0, 180, 0, 204), (0, 0, 32, 64))
            mask.save(folder / f"fixture_{component}_Mask.png")
        spec = Image.new("RGBA", (64, 64))
        spec.paste((0, 0, 0, 76), (10, 10, 54, 54))
        spec.save(folder / "fixture_Hair_Spec.png")
        for ext in ("blend", "fbx"):
            source = folder / f"fixture.{ext}"
            digest = hashlib.sha256(source.read_bytes()).digest()
            cmd = [sys.executable, str(ROOT / "scripts/prep.py"), "study", str(source)]
            options = ["--blender", blender, "--width", "480", "--samples", "4"]
            inventory = folder / f"inspection-{ext}"
            subprocess.run([*cmd, str(inventory), *options, "--inspect-only"], check=True)
            info = json.loads((inventory / "study.json").read_text(encoding="utf-8"))
            assert len(info["meshes"]) == 3 and info["front"] is None
            assert not list(inventory.glob("*.png"))
            result = folder / f"renders-{ext}"
            subprocess.run([*cmd, str(result), *options, "--front=-Y", "--exclude", "Extra*"],
                           check=True)
            info = json.loads((result / "study.json").read_text(encoding="utf-8"))
            assert set(info["selected"]) == {"Main", "Marker"}
            assert "landmarks" not in info
            assert info["shading"]["style"] == "figure"
            assert set(info["shading"]["automatic_maps"]) == {"hair_mask", "hair_spec", "body_mask"}
            assert info["camera"]["views"]["left"]["location"][0] > 0
            assert (result / "alignment.json").is_file()
            with Image.open(result / "preview.png") as preview:
                assert preview.mode == "RGB" and preview.getpixel((0, 0)) == (232, 232, 232)
            sheets = []
            for mode in ("flat", "shaded"):
                with Image.open(result / f"{mode}.png") as sheet:
                    assert sheet.size == (480, 270)
                    sheets.append(sheet.getchannel("A"))
                    for i, view in enumerate(("front", "left", "back")):
                        with Image.open(result / mode / f"{view}.png") as image:
                            crop = sheet.crop((160 * i, 0, 160 * (i + 1), 270))
                            assert image.size == crop.size
                            assert not ImageChops.difference(crop, image).getbbox(alpha_only=False)
            assert not ImageChops.difference(*sheets).getbbox()
            if ext == "blend":
                for variant, extra in (
                    ("simple", ["--shading", "simple"]),
                    ("face", ["--no-auto-maps", "--material", "*Hair=face",
                              "--material", "*Body=expression"]),
                ):
                    other = folder / variant
                    subprocess.run([*cmd, str(other), *options, "--front=-Y", "--exclude",
                                    "Extra*", *extra], check=True)
                    report = json.loads((other / "study.json").read_text(encoding="utf-8"))
                    assert report["shading"]["shared_face_shading"] == (variant == "face")
                    assert not report["shading"]["maps"]
                    with Image.open(other / "flat.png") as a, Image.open(result / "flat.png") as b:
                        assert not ImageChops.difference(a, b).getbbox(alpha_only=False)
                    with Image.open(other / "shaded.png") as a, Image.open(result / "shaded.png") as b:
                        delta = ImageChops.difference(a, b)
                        assert delta.getbbox(alpha_only=False) and not delta.getchannel("A").getbbox()
            assert hashlib.sha256(source.read_bytes()).digest() == digest
    print("Blender and FBX reference checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default="blender")
    run(parser.parse_args().blender)
