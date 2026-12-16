# Local preparation tools

These commands are for the agent. The user can leave the source files in place. Use Python 3.11 or newer and Pillow in the agent's working environment. Run from the repository root.

```sh
python -m pip install -r requirements.txt
python scripts/prep.py inventory work/example/input work/example/inventory.json
python scripts/prep.py split work/example/shaded.png work/example/views
python scripts/prep.py pack work/example/views/front.png work/example/views/left.png work/example/views/back.png work/example/combined.png
python -m unittest discover -s tests -v
```

The tool runs locally. It creates new outputs and refuses to replace existing files or split directories. Use a new revision path when rerunning. Keep inventories private, as relative filenames may identify a project.

## Inventory

Scan a permitted folder recursively for common model and image extensions. The JSON records relative paths, sizes, SHA-256 hashes, duplicate matches, and image dimensions when readable. It does not load mesh data or decide which model depicts a character. Inspect the contents separately. A hash identifies identical bytes, not visual similarity.

## Study

Use Blender in background mode for `.blend` and `.fbx` files. Tested with Blender 5.2.2. Supply `--blender` with the path to the executable if it is outside the command search path. The helper starts Blender with factory settings and automatic script execution disabled. It creates a temporary scene and never saves over the source.

```sh
python scripts/prep.py study work/example/base.fbx work/example/measure --inspect-only
python scripts/prep.py study work/example/base.fbx work/example/preview --include "Head*" --include "OutfitA*" --width 960 --samples 2
python scripts/prep.py study work/example/clean.blend work/example/final --front=-Y --exclude "Scenery*" --samples 16
```

1. Read `study.json` for mesh names, evaluated triangle counts, UV layers, bounds, material images, bone counts, and basic source weight statistics. The report covers meshes in the active view layer. Weights count positive vertex group assignments to deform bones. Rigid bone parenting needs separate inspection.
2. Inspect the thumbnails and choose one costume. The default includes all visible meshes enabled for rendering. Use repeatable, case-sensitive `--include` and `--exclude` patterns to isolate the intended pieces. Exclusions take precedence. The example names are placeholders for actual mesh names.
3. Front is the direction from the model toward the front camera in a Z-up scene. Auto mode estimates it from paired limb names. Check the result visually. If the rig is missing or ambiguous, supply `--front=-Y`, `--front=+Y`, `--front=-X`, or `--front=+X`. Objects facing a diagonal direction need alignment on a working copy.
4. The tool renders the current evaluated pose with three orthographic cameras at one scale. It takes base color and opacity from a Principled BSDF, then adds soft shading from camera-space normals for the shaded pass. This is a MatCap-style preview. Inspect custom shaders, atlas-driven expressions, missing textures, and alpha. Convert unsupported materials to a simple preview setup in a private copy. Non-mesh objects and collection instances require conversion to meshes first.
5. Open `flat.png` and `shaded.png` plus their three individual PNGs in `flat/` and `shaded/`. The default sheet is 3072 x 1728. The tool checks for empty or clipped frames, identical alpha masks across treatments, and a visible RGB difference. See `alignment.json` for occupied bounds. These checks cannot establish identity, correct view order, or design fidelity. Check the face and asymmetric details manually as the executing agent.

Run the optional Blender smoke test with `python tests/blender_smoke.py --blender blender`. It builds a temporary synthetic scene, exercises inspection and rendering, and checks the original file and image alignment.

## Split

Expect one row ordered **front, character's left, back**. Confirm the order visually. The default looks for clear vertical gutters near the thirds of a transparent or plain background. It saves full-height, lossless PNG crops and a `layout.json` with the source size and cut positions. It never discards columns. Unequal crops are expected when the gutters are off-center.

- Use `--equal` for a known, equal-width layout, including sheets created by the pack command. The width must be divisible by three.
- Use `--cuts 1024 2048` for verified pixel boundaries. Reuse those cuts on a matching sheet of the same dimensions.
- Use `--tolerance 10` to protect faint edges. The default is 20 on an 8-bit scale. The threshold affects detection only.
- Lines, text, gradients, shadows, and low-contrast details can confuse detection. Inspect every crop, especially detached hair ornaments and fingertips. If there is no safe cut, correct the layout first. Never trim through a character to satisfy an aspect ratio.

## Pack

Supply three aligned inputs in the stated order. The default output is a 3072 x 1728 transparent PNG. Use `--width 1920 --background "#ffffff"` for a white 1920 x 1080 canvas. Width must be divisible by 48 for three equal panels at 16:9. Inputs are converted to 8-bit RGBA.

A single scale fits the largest width and height into each panel. Every image is centered horizontally and aligned at its bottom edge. The tool pads instead of stretching or clipping. It does not detect feet, rotate views, or remove backgrounds. Match baselines and scale before packing. For opaque sources, select a matching background for the padding. This utility operates on reference images, not production texture maps.
