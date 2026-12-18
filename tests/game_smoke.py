"""Build and render a synthetic matrix of game passes without local character data."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.game_maps import starter
from scripts.game_shader import ROLES

TAGS = [*ROLES, "C-Simple", "C-General_Layer4", "C-General_Layer4",
        "C-Hair", "C-Hair", "C-Weapon", "C-Weapon", "C-Simple",
        "C-General_Layer4", "C-General_Layer4"]
ROWS = len(TAGS) // 4
BUILD = """
import bpy, json, sys
from pathlib import Path
path = Path(sys.argv[-1])
rows = json.loads((path.parent / "paint" / "materials.json").read_text())["materials"]
bpy.ops.wm.read_factory_settings(use_empty=True)
# One mesh with a different material per box. Every front face looks toward -Y.
v, f = [], []
for index, row in enumerate(rows):
    x, z = index % 4 - 1.5, (len(rows)//4-1)/2 - index//4
    start = len(v)
    v.extend((x+a*0.4,b*0.18,z+c*0.4) for b in [-1,1] for a,c in [(-1,-1),(1,-1),(1,1),(-1,1)])
    f.extend([[start+i for i in face] for face in ((0,1,2,3),(4,7,6,5),(0,4,5,1),(1,5,6,2),(2,6,7,3),(3,7,4,0))])
mesh = bpy.data.meshes.new("Squares")
mesh.from_pydata(v,[],f)
obj = bpy.data.objects.new("Samples",mesh)
bpy.context.scene.collection.objects.link(obj)
for row in rows:
    mesh.materials.append(bpy.data.materials.new(row["name"]))
uv = mesh.uv_layers.new(name="Paint")
for poly in mesh.polygons:
    poly.material_index = poly.index // 6
    for i,coord in zip(poly.loop_indices,((0,0),(1,0),(1,1),(0,1))):
        uv.data[i].uv = coord
color = mesh.color_attributes.new(name="Weight",type="FLOAT_COLOR",domain="POINT")
for p in color.data:
    p.color=(1,1,1,0.75)
mesh.update()
bpy.ops.wm.save_as_mainfile(filepath=str(path))
"""

REOPEN = """
import bpy, sys
from pathlib import Path
scene=bpy.context.scene
assert scene.camera and scene.camera.data.type=='PERSP'
assert scene.view_settings.view_transform == "Standard"
assert len(bpy.data.objects["Samples"].data.vertices)==28*8
assert len(bpy.data.objects["Samples"].data.polygons)==28*6
images=[i for i in bpy.data.images if i.name.startswith("BA | ")]
assert images and all(i.packed_file and min(i.size)>0 and i.alpha_mode=="CHANNEL_PACKED" for i in images)
for obj in scene.objects:
    if obj.type=="MESH":
        for slot in obj.material_slots:
            assert slot.material.get("game_shader")
            assert all(link.is_valid for link in slot.material.node_tree.links)
shell=bpy.data.objects["Samples"].evaluated_get(bpy.context.evaluated_depsgraph_get())
assert len(shell.data.polygons)>28*6
scene.render.filepath=sys.argv[-1]
bpy.ops.render.render(write_still=True)
"""


def write_maps(root):
    dest = root / "paint"
    info = starter([f"Swatch{i:02}={tag}" for i,tag in enumerate(TAGS)],(8,8),dest)
    path = Path(info["inputs"])
    table = json.loads(path.read_text())
    table["axes"]={"Axis X":[0,0,-1],"Axis Y":[0,-1,0],"Axis Z":[1,0,0]}
    for i,row in enumerate(table["materials"]):
        row["uv"]="Paint"
        row["vertexColor"]="Weight"
        slots=row["textures"]
        prop=row["rawProperties"]
        prop["_Cull"]=2
        if "_MainTex" in slots:
            alpha = 0 if i in (0,19,20,26,27) else 255
            image=Image.new("RGBA",(8,8),(128,92,68,alpha))
            if i==18:
                row["keywords"]=["_CHAR_CUTOUT_MODE"]
                prop["_Cutoff"]=0.5
                image.paste((128,92,68,0),(0,0,4,8))
            image.save(dest/slots["_MainTex"]["file"])
        if row["shader"].endswith("Transparent"):
            prop["_Tint"]=[1,1,1,.5]
        if row["shader"]=="C-Transparent-ST":
            prop.update(_SeeThroughMinValue=.25,_SeeThroughTransparency=0,_SeeThroughSmoothness=.8)
            Image.new("RGBA",(8,8),(0,128,0,0)).save(dest/slots["_MaskTex"]["file"])
        if i in (19,20,26,27):
            layer = {19:0,20:1,26:2,27:3}[i]
            prop["_ShadowTintR4"]=[.08,.25,.5,.84]
            prop["_ShadowThreshold4"]=[1,1,1,1]
            Image.new("RGBA",(8,8),(0,255,0,32+64*layer)).save(dest/slots["_MaskTex"]["file"])
        if i in (21,22):
            prop.update(_SpecDirMultiplier=[0,0,-.055,0],_SpecStrength=2.)
            Image.new("RGBA",(8,8),(128,128,255,255 if i==22 else 0)).save(dest/slots["_HairSpecTex"]["file"])
        if i in (23,24):
            slots["_SourceTex"]["filter"]=0
            Image.new("RGBA",(8,8),(0,255 if i==24 else 128,0,255)).save(dest/slots["_SourceTex"]["file"])
        if i==25:
            prop["_Cull"]=1
    path.write_text(json.dumps(table),encoding="utf-8")
    return path


def verify(folder):
    report=json.loads((folder/"study.json").read_text(encoding="utf-8"))
    bindings=report["shading"]["bindings"][0]
    assert report["shading"]["reopened"] and bindings["directions"]=="normal"
    assert [m["shader"] for m in bindings["materials"]] == TAGS
    assert report["camera"]["views"]["three-quarter"]["type"] == "PERSP"
    with Image.open(folder/"angles/front.png") as im:
        assert im.getchannel("A").getbbox()
        assert im.getchannel("A").getextrema()[1] == 255
        assert im.getchannel("A").getextrema()[0] == 0
    with Image.open(folder/"angles/three-quarter.png") as im:
        assert im.getchannel("A").getbbox()

def run(blender, root):
    table=write_maps(root)
    source=root/"synthetic.blend"
    script=root/"build.py"
    script.write_text(BUILD,encoding="utf-8")
    start=[blender,"-b","--factory-startup","--disable-autoexec","--python-exit-code","1"]
    subprocess.run([*start,"-P",str(script),"--",str(source)],check=True)
    before=hashlib.sha256(source.read_bytes()).digest()
    output=root/"render"
    command=[sys.executable,str(ROOT/"scripts/prep.py"),"study",str(source),str(output),
             "--blender",blender,"--shading","game","--game-inputs",str(table),
             "--front=-Y","--width","960","--samples","4"]
    subprocess.run(command,check=True)
    assert before==hashlib.sha256(source.read_bytes()).digest()
    verify(output)
    with tempfile.TemporaryDirectory() as temp:
        isolated=Path(temp)
        copy=isolated/"reopened.blend"
        shutil.copyfile(output/"game.blend",copy)
        test=isolated/"check.py"
        test.write_text(REOPEN,encoding="utf-8")
        png=isolated/"check.png"
        subprocess.run([*start,str(copy),"-P",str(test),"--",str(png)],check=True)
        with Image.open(output/"angles/three-quarter.png") as a,Image.open(png) as b:
            assert not any(channel.getbbox() for channel in ImageChops.difference(a,b).split())
    print("RESULT",json.dumps({"passes":len(ROLES),"samples":len(TAGS),"portable":True}))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--blender",default="blender")
    options=cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(options.blender,Path(tmp))
