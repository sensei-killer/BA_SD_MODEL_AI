"""Prepare independent PNG channels, check game material bindings, and sample them by UV."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

if __package__:
    from .game_shader import ROLES, maps, slots_for
    from .game_shader.inputs import load_table, summary
    from .game_shader.probe import probe
else:
    from game_shader import ROLES, maps, slots_for
    from game_shader.inputs import load_table, summary
    from game_shader.probe import probe


def starter(materials, size, output):
    """Seed neutral paint layers. This is a wiring check, not a character palette."""
    if output.is_symlink() or output.exists():
        raise FileExistsError("Choose a new starter folder")
    output.parent.mkdir(exist_ok=True, parents=True)
    rows = []
    with TemporaryDirectory(dir=output.parent, prefix=".paint-") as temp:
        stage = Path(temp) / "paint"
        stage.mkdir()
        for index, rule in enumerate(materials, 1):
            name, sep, shader = rule.rpartition("=")
            if not name.strip() or not sep or shader not in ROLES:
                raise ValueError(f"Use NAME=SHADER. See 'list' for supported variants. Got {rule}")
            kind = ROLES[shader]
            props, textures = {}, {}
            if kind == "Body":
                for c in "RGB":
                    props["_ShadowTint" + c + "4"] = [0.5] * 4
                props["_ShadowThreshold4"] = [0.5] * 4
            if kind in ("Body", "General", "Face", "Hair", "ST"):
                props["_MaskGSensitivity"] = 1.0
            if kind == "ST":
                props.update(_MaskRtoG=1., _SeeThroughTransparency=0.,
                             _SeeThroughSmoothness=0.8, _SeeThroughMinValue=0.45)
            if kind in ("Body","Hair","Face","General","Weapon") and "NoOutline" not in shader:
                props["_OutlineTint"] = [0.36,0.36,0.36,1.]
            if shader.endswith("-Inline"):
                props.update(_InlineAmount=1., _InlineTint=[.4,.4,.4,1.])
            if kind == "Weapon":
                props["_SpecStrong"] = 1.
            for slot in slots_for(shader):
                filename = f"{index:02d}{slot}.png"
                rgba = {
                    "_MainTex": (192,192,192,255),
                    "_MaskTex": (0,128,255 if kind == "ST" else 0,32 if kind == "Body" else 255),
                    "_HairSpecTex": (255,128,128,0),
                    "_SourceTex": (0,128,0,255),
                }[slot]
                maps.pack([str(c) for c in rgba], stage / filename, size)
                textures[slot] = {"file": filename, "imageSpace":"sRGB" if slot=="_MainTex" else "Non-Color",
                                  "filter":1,"wrap":[1,1]}
            rows.append({"name":name,"shader":shader,"textures":textures,"rawProperties":props})
        manifest = stage / "materials.json"
        manifest.write_text(json.dumps({"version":1, "materials":rows}, indent=2) + "\n", encoding="utf-8")
        result = load_table(manifest)
        if output.exists() or output.is_symlink():
            raise FileExistsError("Choose a new starter folder")
        stage.rename(output)
    return {"inputs":str(output / manifest.name), "materials":len(rows), "images":result["images"],
            "note":"Neutral starting values only. Paint the maps and check the coefficients against a reference."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action",required=True)
    actions.add_parser("list",help="List shader identifiers and required texture slots")
    start = actions.add_parser("init",help="Create neutral maps and an editable material table")
    start.add_argument("output",type=Path)
    start.add_argument("--material",action="append",required=True,metavar="NAME=SHADER")
    start.add_argument("--size",nargs=2,type=int,required=True,metavar=("W","H"))
    for name, help_text in (("inspect","Measure channel ranges and alpha bands"),("split","Write lossless grayscale planes")):
        sub = actions.add_parser(name,help=help_text)
        sub.add_argument("png",type=Path)
        if name=="split":
            sub.add_argument("output",type=Path)
    pack = actions.add_parser("pack",help="Merge four 8-bit grayscale PNGs or byte constants")
    pack.add_argument("output",type=Path)
    for channel in "rgba":
        pack.add_argument("--"+channel,required=True,metavar="PNG_OR_BYTE")
    pack.add_argument("--size",nargs=2,type=int,metavar=("W","H"))
    direction = actions.add_parser("direction",help="Encode a renderer-local direction as RGB bytes")
    direction.add_argument("xyz",nargs=3,type=float)
    for name, help_text in (("check","Verify a complete table without Blender"),("probe","Read one UV and its palette, mask and alpha terms")):
        sub = actions.add_parser(name,help=help_text)
        sub.add_argument("table",type=Path)
        sub.add_argument("--source",type=Path,help="Source .blend for exported binding and model checks")
        if name=="probe":
            sub.add_argument("material")
            sub.add_argument("--uv",nargs=2,type=float,required=True,metavar=("U","V"))
    opt = parser.parse_args(argv)
    if opt.action=="init":
        result = starter(opt.material,opt.size,opt.output)
    elif opt.action=="list":
        result = {tag:{"role":role,"slots":slots_for(tag)} for tag,role in ROLES.items()}
    elif opt.action=="inspect":
        result = maps.inspect(opt.png)
    elif opt.action=="split":
        result = maps.split(opt.png,opt.output)
    elif opt.action=="pack":
        result = maps.pack([opt.r,opt.g,opt.b,opt.a],opt.output,opt.size)
    elif opt.action=="direction":
        result = maps.direction(opt.xyz)
    else:
        table = load_table(opt.table,opt.source)
        result = summary(table) if opt.action=="check" else probe(table,opt.material,opt.uv)
    print(json.dumps(result,allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError,ValueError,KeyError,Image.DecompressionBombError) as exc:
        sys.exit(f"Error: {exc}")
