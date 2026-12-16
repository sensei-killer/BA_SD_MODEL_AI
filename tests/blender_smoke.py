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
    mat = bpy.data.materials.new(name)
    node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    node.inputs["Base Color"].default_value = color
    obj.data.materials.append(mat)
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "fixture.blend"))
bpy.ops.export_scene.fbx(filepath=str(folder / "fixture.fbx"), bake_anim=False)
print("RESULT", len(bpy.data.meshes))
"""


def run(blender):
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        script = folder / "make_fixture.py"
        script.write_text(FIXTURE, encoding="utf-8")
        subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec",
                        "--python-exit-code", "1", "-P", str(script), "--", str(folder)], check=True)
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
            assert info["camera"]["views"]["left"]["location"][0] > 0
            assert (result / "alignment.json").is_file()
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
            assert hashlib.sha256(source.read_bytes()).digest() == digest
    print("Blender and FBX reference checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default="blender")
    run(parser.parse_args().blender)
