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

## Optional Gemini image generation

Use the [Chrome adapter and manifest guide](../scripts/gemini/README.md) for an authorized image request. Keep each character's files in its own private job directory. The adapter is self-contained in this checkout. Install its optional dependencies with `npm ci --prefix scripts/gemini --ignore-scripts`. The other tools work without Node.js.

Run `python scripts/gemini_web.py work/example/gemini.web.json` to check the local queue without a browser. Before submitting a material edit, verify that its parent is the reviewed color sheet and the other input supplies only the surface finish. Check the source skeleton in the same camera before accepting a new master. Preserve an existing knee bend and correct any shift caused by compositing.

## Optional character lookup

Use this only to locate a missing base in an authorized local installation. Skip it when the model is available or the brief only calls for a style. The other commands work independently. Keep all bundles, names, indexes, and extracted files private.

With a local configuration in place, go directly from a name to a private reference. The examples use fictional names.

```sh
python scripts/unpack.py "Sample Winter" --out work/example/study/base
python scripts/prep.py study work/example/study/base/sample_winter.blend work/example/study/views
```

The first command checks the selected files and saves a [character export](#character-export) in a new directory. Reuse that directory on later runs. The second command renders clean views from the same Blender file.

### Local setup

Plain lookup and table export use only Python's standard library. Install `UnityPy` only for `--files` or `--out` with `python -m pip install UnityPy==1.23.0`. Extraction also needs Blender. The helper was tested with Blender 5.2.2.

Use `--config PATH` or put a private `unpack.json` in a `shared/` folder alongside the checkout. Use paths relative to the configuration file for the data folders. Set `blender` to an executable on the search path or an absolute path. All fields except `index` are optional for plain lookup.

```json
{
  "index": "indexes",
  "root": "bundles",
  "preload": "shared-bundles",
  "blender": "blender",
  "aliases": {"Sample Winter": "sample_winter", "Example": "ch0123"}
}
```

| Existing file in the index folder | When needed | Expected data |
| --- | --- | --- |
| `bundle_index.json` | Lookup | A `bundles` object keyed by filename, with object counts under `types` and optional byte count `size` |
| `bundle_files.json` | File list or extraction | Bundle filename to list of internal serialized file names (CAB IDs) |
| `preload_cab_map.json` | Shared dependencies | CAB ID to filename under `preload` |

To run without a configuration, pass `--index` with a file or directory. Add `--root`, `--preload`, and `--blender` as needed. An explicit `--index` skips the default configuration. Use `--config` as well to override individual settings.

### Lookup options

| Goal | Command |
| --- | --- |
| Get one mesh filename as JSON | `python scripts/unpack.py sample_winter` |
| List the selected source paths without creating files | `python scripts/unpack.py ch0123 --files` |
| Select a numbered outfit from the reported options | `python scripts/unpack.py ch0123 --body CH0123_Body02 --out work/example/study/alternate` |
| Export a separate cafe rig when present | `python scripts/unpack.py ch0123 --cafe --out work/example/study/cafe` |
| Export an optional cross-reference for people to read | `python scripts/unpack.py --table local/characters.tsv` |

Use an exact asset key, a numeric shortcut such as `123` for `ch0123`, or a local name. For multilingual lookup, set `aliases` to the relative path of a private UTF-8 TSV. Give each row an `asset_key` and any of these columns.

| Column | Contents |
| --- | --- |
| `zh`, `en`, `ja`, `ko` | Chinese, English, Japanese, and Korean display names, including the costume for variants |
| `aliases` | Short names, alternate spellings, and other word orders separated by ` / ` |
| `mesh_bundle` | Optional snapshot for review. The index always supplies the current filename. |

Plain lookup returns available display names in `names`, even for an exact key. An exact key still works without a table. Names accept differences in case, spacing, hyphens, underscores, and half-width or full-width parentheses. Shared short names list candidates with their full names. Use the confirmed full name or exact key for extraction. Table export preserves the language columns. The lookup is offline and does not require a table refresh per job.

The lookup filters character dependency bundles by mesh, skinned renderer, and animator counts. Ambiguous names list candidates. Resolve the choice from available evidence. If a selected file is missing or its size changed, check the file and its index. The tool never rebuilds the index.

### Multiple versions

When the brief calls for every version of one character, go directly to the batch command. Omit `--views` if only the editable models and maps are needed.

```sh
python scripts/unpack.py "Sample Name" --all-variants --views --out work/example/study/models
```

The tool matches full names in the private table after removing a trailing parenthesized costume. It prefers English when present and checks shared translations to avoid merging unrelated names. Without display names, the scan covers only the resolved key and reports that limit. A shared nickname alone cannot merge characters. Each key is checked for numbered bodies and a separate cafe rig. The main and cafe rigs share a halo when appropriate and keep their own attachments.

The new output contains `variants.json` and one directory per model. Read the short index first. A key may have several folder names such as `sample`, `sample-cafe`, or `sample-body02`. Keep those folders separate because two variants can use the same filenames. Use `--all-variants --files` to list inputs without Blender. For just one cafe model, use `--cafe`. A missing cafe rig produces an error. The tool never substitutes the main rig.

With `--views`, a batch of two or more models also includes `comparison.png`. The front views share a scale and baseline. Use that image to choose references before opening individual projects.

### Character export

Use `--out` for a character reference. It keeps one outfit, the halo, carried items, equipment, and accessories attached to the model. The tool starts with mesh renderers in the selected character's model files, checks each hierarchy and mesh name, then follows the selected material slots. It skips alternate bodies, outline meshes, effects, and cutscene sets before collecting their maps. The default Blender file contains no hidden library of extras.

| Output | Contents |
| --- | --- |
| `<key>.blend` | Editable character, rig, and attachments with packed textures. The tool reopens the file and checks that all exported meshes are visible, all materials belong to meshes, and all images belong to materials. |
| `<key>.fbx` | Displayed character and attachments, skinning, skeleton, UVs, and embedded base images. Blender reimports a separate copy in a clean scene before the tool publishes the output folder. |
| `textures/Character/` | Original decoded PNGs, including masks and other maps that the FBX may omit. |
| `textures/Preview/` | Optional static display maps. The Blender file packs both the source maps and the display maps. |
| `views/` | With `--views`, clean flat and shaded sheets, their six individual views, and a separate preview with attachments under `attachments/`. |
| `assets.json` | Mesh and material IDs, texture slots, UV scale and offset, renderer placements, and the displayed outfit. |
| `source.json` | Export mode, input bundles, output inventory, FBX check, and warnings. |

To select a numbered outfit, pass `--body` with its exact mesh name. The default and full modes use the first numbered body in name order if unspecified. Check the preview against the brief. Unnumbered parts are shared.

The character export checks the renderer name as well as the mesh name for reused parts. A garment with a misleading outline suffix needs both a separate outline copy and a joint shared with the character. A placeholder on a single-slot attachment can take its material from a unique renderer with the same relative path and type in the matching prefab. The tool records that substitution in `assets.json`.

The reader groups compressed skin weights using integer sums so rounding cannot shift later bone assignments. It rejects incomplete or unused data. If two triangles share the same three indices with opposite winding, the tool duplicates the points for the second side so Blender keeps both faces. Each copy retains its source attributes and weights. In `assets.json`, `backface_sources` lists the original vertex indices in the order the copies were appended. Vertex counts include the copies.

For supported opaque glow materials, the display copy preserves RGB and sets opacity to full. Other materials can still use the original alpha. A white or uniformly skin-colored mouth patch can use the selected atlas tile when its UVs are isolated and nearby face samples agree. The eyes and mouth can share one material across separate meshes in the same coordinate space. The tool checks the pixels covered by the mouth and leaves painted expressions alone. The source texture slots stay intact. Check `preview_maps` for the inputs, tile, and sampled color. These are static previews. Keep the originals for shader work.

The default export checks the reimported FBX against the source triangles, material assignments, UVs, bone parents, weights, image contents, and texture connections. Add `--views` to render 3072 x 1728 turnarounds and compare the visible attachments in all three directions using a relocated FBX. The comparison measures opacity and visible base color. A warning identifies the view if more than 0.5% of visible pixels differ by over 12 levels on an 8-bit channel. See `views.fbx_comparison` and `warnings` in `source.json`. Review the affected material or view first.

For a default or full Blender export, `study` renders the visible `Character` group, including the halo. Use `--include "*"` to include visible attachments. Rendering leaves the source unchanged. FBX files follow the ordinary visible-mesh rules.

Use `--study-only` for the smaller Blender-only reference with key-prefixed body, head, face, hair, and halo parts. This mode stores preview PNGs beside the model and requires `--body` when several numbered outfits are available. All three modes support `--files` to list dependencies without creating files.

### Full source export

Reserve `--full` for an explicit request for the extended library or its extra assets. Use a separate private directory.

```sh
python scripts/unpack.py "Sample Winter" --full --out work/example/study/full
```

The Blender file also keeps other outfits, outlines, effect geometry, and scene geometry in hidden collections. It packs the collected materials and images. Additional PNGs go under `textures/Effects` and `textures/Scene` as applicable. A BC6H lightmap also has a DDS with the original compressed mip levels for HDR data. The FBX stays focused on the displayed character and attachments.

This mode matches exact character keys in the index and container paths. It follows preload ranges, renderer references, material maps, and linked effect prefabs. It saves one editable object per distinct mesh and records repeated placements and engine resource IDs in `assets.json`. It never copies entire shared bundles.

### Reference limits

These tools reconstruct static references from compiled assets. They preserve source triangles, UVs, material slots, bind positions, and weights where available. Bone display lengths are approximate. Check the preview for missing accessories, the intended outfit, and a complete face. Unusual naming, split bundles, or items attached only at runtime may need separate inspection. Items can sit apart in the bind pose.

The tools cannot recover the artist's original FBX bytes or layered artwork. They do not simulate particles, game shaders, animation, or runtime attachments. A mouth atlas may be packed even if the static preview lacks a mouth. Check verified facial references and review `source.json` for warnings. The source bundles remain read-only.

Run `python tests/reference_smoke.py --blender blender` to test all three exports with synthetic data. The test checks UVs, normals, packed images, skin deformation, collection contents, FBX reimport, and default study selection.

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
2. Inspect the thumbnails and choose one costume. Ordinary inputs include all visible meshes enabled for rendering. Blender files from the default and full exports use their visible character group. Use repeatable, case-sensitive `--include` and `--exclude` patterns to isolate the intended pieces. Exclusions take precedence. The example names are placeholders for actual mesh names.
3. Front is the direction from the model toward the front camera in a Z-up scene. Auto mode estimates it from paired limb names. Check the result visually. If the rig is missing or ambiguous, supply `--front=-Y`, `--front=+Y`, `--front=-X`, or `--front=+X`. Objects facing a diagonal direction need alignment on a working copy.
4. The tool renders the current evaluated pose from three orthographic views at one scale. It takes base color and opacity from a Principled BSDF, then applies the selected material treatment to a temporary copy for the shaded pass. Inspect custom shaders, atlas-driven expressions, missing textures, and alpha. Convert unsupported materials to a simple preview setup in a private copy. Non-mesh objects and collection instances require conversion to meshes first.
5. Open `flat.png` and `shaded.png` plus their three individual PNGs in `flat/` and `shaded/`. The default sheet is 3072 x 1728. The tool checks for empty or clipped frames, identical alpha masks across treatments, and a visible RGB difference. See `alignment.json` for occupied bounds. These checks cannot establish identity, correct view order, or design fidelity. Check the face and asymmetric details manually as the executing agent.

### Material settings

The default `--shading figure` uses broad, camera-relative highlights and short-range ambient occlusion. The output includes a light gray `preview.png` for review. Use the transparent `shaded/` views for modeling and `flat.png` for color sampling. To compare against the original uniform shading, run a separate study with `--shading simple`. Keep the same sample count, width, and source pose.

The agent can override inferred material names with repeatable, case-sensitive patterns such as `--material "*Fringe*=hair" --material "*Uniform*=cloth"`. The last matching rule wins. Available roles are `hair`, `cloth`, `skin`, `face`, `expression`, `detail`, `accent`, `body`, and `matte`. Unknown materials use matte shading. Where possible, expression decals share shading with the closest face surface. Check `study.json` for the assigned roles, active maps, and whether face shading was shared.

For a model named `Sample.fbx` or `Sample.blend`, the tool checks for these optional PNGs beside the model or in `textures/Character` for default and full exports. Automatic selection requires a matching base image size, compatible channel values, and one matching material named `Sample_Hair` or `Sample_Body`. This convention is specific to some exports. Always inspect the results.

| Optional file | Manual override | Expected data |
| --- | --- | --- |
| `Sample_Hair_Mask.png` | `--hair-mask` | Green marks the edges of hair locks. |
| `Sample_Hair_Spec.png` | `--hair-spec` | Alpha marks the soft highlight bands. A temporary copy is softened. |
| `Sample_Body_Mask.png` | `--body-mask` | Packed alpha near 0.2 indicates skin, 0.6 indicates trim, and 0.4 or 0.8 indicates fabric. |

Pass `--no-auto-maps` to skip discovery. Manual overrides take the path to a verified map and affect all materials with its corresponding role. They use the active render UVs. If several atlases share a role, isolate the correct materials first. Never use a highlight mask as evidence of a physical cut in a surface.

Run the optional Blender smoke test with `python tests/blender_smoke.py --blender blender`. It builds a temporary scene and checks both treatments, atlas discovery, file integrity, and image alignment.

## Proportion guides

Use the [turnaround skill](../.agents/skills/ba-sd-turnarounds/SKILL.md) with one neutral, verified study. Leave out separate props and effects. Keep all output paths private and choose a new directory for each run.

```sh
python scripts/turnaround.py build work/example/final work/example/guide
python scripts/turnaround.py check work/example/guide/targets.json work/example/flat.png work/example/flat-review --marks work/example/flat-marks.json
python scripts/turnaround.py check work/example/guide/targets.json work/example/shaded.png work/example/shaded-review
```

- **Build** uses the study camera and ankle midpoint to align all three views on white. Use `game-scale.png` as the pose and scale input. Check `overlay.png` privately before adapting `proportions.txt` for the prompt. Save `targets.json` with the job. The default `--height 0.75 --sole 0.90` reserves 15% above the main crown and 10% below the feet. Adjust framing for all views together. Use a width of at least 480 pixels, divisible by 48.
- **Landmarks** in `study.json` are estimates for one compatible Bip001 rig in the rendered pose. Verify eye groups, chin, central hair strip, footwear and fingertips visually. A hat can hide the actual crown. For unsupported rigs or a bad estimate, pass `--landmarks file.json` with verified measurements in the same world units as the camera. The minimal format below uses fictional values. Optional paired joint coordinates use world XYZ in left, right order under `joints`. Keep source measurements and any revised character targets in separate files.

```json
{"origin":[0,0,0],"heights":{"crown":2,"eyes":1.5,"chin":1.3,"fingertips":0.8},"span":1.2}
```

Here `origin` is the point on the ground below the ankle midpoint. Heights run up from the soles. Span is the horizontal distance between the outer fingertips. Include measured shoulder, elbow, wrist, hip, knee and ankle heights when available.

- **Check** draws the targets on a copy of a 16:9 sheet without fitting individual panels. Optionally supply visible measurements in pixels from the top of that sheet. Only `span` is a width and applies only to front and back. Use separate marks for each image, especially when resolution changes.

```json
{"front":{"crown":80,"eyes":210,"chin":250,"sole":490,"span":282},"left":{"sole":490},"back":{"sole":490}}
```

Read `comparison.json` and inspect the overlay. Positive drift means higher or wider. `drift_pct_height` compares the fixed canvas as a percentage of target body height. With both soles and crown marked, `proportion_diff_pp` compares body ratios in percentage points. If only the framing changed, correct the framing and leave the body alone. Missing observations remain unverified. The tool does not recognize anatomy in generated images or decide acceptance. Check the artwork, camera direction, actual rig, limb thickness and intentional proportion changes before continuing.

## Split

Expect one row ordered **front, character's left, back**. Confirm the order visually. The default looks for clear vertical gutters near the thirds of a transparent or plain background. It saves full-height, lossless PNG crops and a `layout.json` with the source size and cut positions. It never discards columns. Unequal crops are expected when the gutters are off-center.

- Use `--equal` for a known, equal-width layout, including sheets created by the pack command. The width must be divisible by three.
- Use `--cuts 1024 2048` for verified pixel boundaries. Reuse those cuts on a matching sheet of the same dimensions.
- Use `--tolerance 10` to protect faint edges. The default is 20 on an 8-bit scale. The threshold affects detection only.
- Lines, text, gradients, shadows, and low-contrast details can confuse detection. Inspect every crop, especially detached hair ornaments and fingertips. If there is no safe cut, correct the layout first. Never trim through a character to satisfy an aspect ratio.

## Pack

Supply three aligned inputs in the stated order. The default output is a 3072 x 1728 transparent PNG. Use `--width 1920 --background "#ffffff"` for a white 1920 x 1080 canvas. Width must be divisible by 48 for three equal panels at 16:9. Inputs are converted to 8-bit RGBA.

A single scale fits the largest width and height into each panel. Every image is centered horizontally and aligned at its bottom edge. The tool pads instead of stretching or clipping. It does not detect feet, rotate views, or remove backgrounds. Match baselines and scale before packing. For opaque sources, select a matching background for the padding. This utility operates on reference images, not production texture maps.
