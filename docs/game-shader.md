# BA Game rendering and texture authoring

Use this tool for a static game appearance check on an authorized reference or an original model. It builds native Blender nodes from a material table. The renderer works without BA Auto Material, a shader binary, a capture, or a separate material survey. Keep all models, maps and job reports private. The [modeling rules](modeling.md) and [acceptance checks](acceptance.md) still apply.

## Export and render

Run from the repository root with Python 3.11+, Pillow and Blender. The examples use fictional names. [Local lookup](tools.md#optional-character-lookup) also needs UnityPy and a private bundle index. An existing model with an authored table needs neither.

```sh
python scripts/unpack.py "Sample Winter" --out work/example/reference --views
python scripts/unpack.py "Sample Winter" --all-variants --views --out work/example/variants
```

The default character export writes the shader data when it finds supported materials. Adding `--views` produces both the existing studies and the game renders. Use `--views --shading figure` for the original studies alone. The game option is independent of `--full` and `--study-only`. Those two modes do not build this table.

| Output under the character folder | What the agent should inspect |
| --- | --- |
| `source.json` | Read `warnings`, `game_shader`, `views.game` and `views.game_attachments`. Each render entry contains relative paths. |
| `assets.json` | Selected mesh IDs, material slots, original texture files, scales and offsets. `maps.base` can be a derived display image. Use `slots` for shader samples. |
| `shader-inputs.json` | Exact material names, shader tags, keywords, raw properties, defaults, texture metadata, PNG digests and channel ranges. Read `excluded` and `expressions`. |
| `shader-geometry.json` | Mesh identity, renderer transform, available root bind and verified outline directions. This file is private model data. |
| `views/game/game.blend` | Reopened render copy with editable nodes and the rig. F12 uses the three-quarter camera. Attachments are hidden for the clean render. |
| `views/game/game.png` and `preview.png` in the same folder | Transparent 3072 × 1728 front, anatomical left and back sheet, plus its gray-background preview. |
| `views/game/angles/` | Individual transparent panels and `three-quarter.png`. The first three views are orthographic. The last uses perspective. |
| `views/game/study.json` | Original mesh counts, camera, frame, occupied bounds, light, per-slot shader, UV, vertex color, axes, culling, transparency and outline method. |
| `views/attachments/game/` | Additional render with visible equipment, at 1536 × 864. When both selections are identical, the report points to the clean render. |
| `variants.json` and `game-comparison.png` | Batch index and front views at one scale for two or more variants. Each variant has its own material table. |

Keep `views/flat.png` for color sampling and proportion checks. The figure study retains its own lighting and checks. The game image can have a different silhouette because of culling, coverage and projected ink. Compare the source and relocated FBX using the existing flat test. Blender node graphs and generated shells stay out of the FBX.

### Rerender an existing Blender file

```sh
python scripts/prep.py study work/example/reference/sample_winter.blend work/example/game-day --front=-Y --shading game --game-light day --samples 16
python scripts/prep.py study work/example/reference/sample_winter.blend work/example/game-check --front=-Y --shading game --include "*" --outline-width 0 --width 960 --samples 4
```

Supply `--blender PATH` if needed. Each output must be new. Game mode reads the adjacent `shader-inputs.json` or an explicit `--game-inputs PATH`. It expects the original `.blend`. Set `--front` if limb names are ambiguous. The usual case-sensitive `--include` and `--exclude` patterns apply. Use widths divisible by 48. This mode writes its own game study. It does not regenerate the flat pair.

- `--game-light formation` is the default. `cafe`, `cool` and `day` select the other measured lighting profiles. In the saved file, edit `BA Game | Lighting` → `Preset` (0–3 in that order). The direction, ambient probe and view response are computed in the nodes. Removing a Blender lamp does not remove a back highlight.
- `--outline-width` accepts 0–6. The default 1 is about 0.1% of the frame width at vertex weight 1. Zero disables the shell. Brow depth correction remains independent.
- Record any fallback. An unknown branch, unsupported keyword, missing dependency or unavailable sampler can leave a slot on its original display material. Look at `staticMaterials`, `staticExpressions`, `unusedRows` and warnings. If no supported pass remains, use the figure study and resolve the missing inputs before claiming a game match.

## Author a material table

Inspect the closest permitted mesh first. Record each texture role, face orientation, individual material slot, target atlas size, occupied UV regions, layer palette, color space and sampling. Keep the approved reference unchanged. Make an editable table for new paint or a new mesh.

```sh
python scripts/game_maps.py list
python scripts/game_maps.py init work/example/paint --size 512 512 --material "Coat=C-General_Layer4" --material "Fringe=C-Hair" --material "Head=C-Face"
python scripts/game_maps.py check work/example/paint/materials.json
python scripts/prep.py study work/example/model.blend work/example/game --front=-Y --shading game --game-inputs work/example/paint/materials.json
```

`init` creates numbered neutral 8-bit PNGs and `materials.json`. Choose sizes from the current model. Edit the maps and coefficients before acceptance. Exact Blender material names control assignment. Every selected slot needs a matching row or a deliberate entry in `excluded`. Unknown slots stop the render. Excluded slots retain their current material and must be checked separately.

A minimal authored table for a four-layer material follows. The palette is illustrative. Each vector is ordered by layer, so layer 1 uses the second number from each of the three tint vectors.

```json
{
  "version": 1,
  "materials": [{
    "name": "Coat",
    "shader": "C-General_Layer4",
    "uv": "UV0",
    "textures": {
      "_MainTex": "coat.png",
      "_MaskTex": {
        "file": "coat-mask.png", "imageSpace": "Non-Color",
        "filter": 1, "wrap": [1, 1], "uvST": [1, 1, 0, 0]
      }
    },
    "rawProperties": {
      "_ShadowTintR4": [0.91, 0.48, 0.50, 0.73],
      "_ShadowTintG4": [0.67, 0.54, 0.62, 0.58],
      "_ShadowTintB4": [0.62, 0.75, 0.80, 0.42],
      "_ShadowThreshold4": [0.35, 0.48, 0.52, 0.42],
      "_MaskGSensitivity": 1.0,
      "_OutlineTint": [0.36, 0.36, 0.36, 1]
    }
  }]
}
```

- Authored paths are relative to the JSON folder. Use single-frame 8-bit RGB or RGBA PNGs inside it. Explicit alpha is required for Layer4 masks, hair direction maps and cutouts. For other RGB maps the missing alpha defaults to 1. Optional `size` and `pngHash` lock a reviewed input. Source-bound tables use the folder of the original model and require matching assets, geometry and image digests. Re-export old references that lack shader data or create an authored table.
- `uv` defaults to the active render UV. `vertexColor` defaults to the active color layer. Set it to `""` to use the default rim weight of 1. Specify `axes` at table or material level as an object with three perpendicular unit vectors named `Axis X`, `Axis Y` and `Axis Z` in Blender object space. The row takes priority. Otherwise the exporter derives them from the renderer and root bind when available. The fallback basis is an estimate and is reported.
- The short PNG form assumes sRGB for `_MainTex` and Non-Color for data. `imageSpace` overrides this for a verified base or weapon map. `filter` is 0 for nearest and 1 for bilinear. `wrap` is `[0,0]` for repeat or `[1,1]` for clamp. `uvST` is `[scaleU, scaleV, offsetU, offsetV]`. Each sampler uses the transformed UV. Defaults are bilinear, clamp and identity.
- Use raw four-component color/vector fields and numeric scalars. The renderer converts selected color fields once. Layer4 palette components, face and hair shadow colors, directions and alpha remain numeric. Single and weapon `_ShadowTint`, weapon `_Color`, `_SpecColor` and `_OutlineTint`, and the keyed `_GlowMaskColor0` receive the measured RGB transfer. Omitted inputs use node defaults. Read back the chosen values before treating an authored approximation as a match.

## Which shader reads which channels

Use the exact table identifiers below. `—` means the measured surface does not read that channel. A saved field or an unused texture node alone does not establish a use. Read the active keyword and blend state as well.

| Shader identifier | Main RGB and A | Mask R | Mask G | Mask B | Mask A | Other |
| --- | --- | --- | --- | --- | --- | --- |
| `C-General_Layer4` | Painted base, opaque or cutout | — | Shadow and view-light bias | Glow | Four sets | Vertex A gates rim |
| `C-General_Layer4-Inline` | Same | Interior lines | Same | Glow | Four sets | Same |
| `C-General_Single`, `C-General_Single-NoOutlineNoShadowcast` | Painted base, opaque or cutout | — | Shadow and view-light bias | Glow | — | Single palette, latter omits outline |
| `C-General_Single-Inline` | Same | Interior lines | Same | Glow | — | Single palette |
| `C-General_Transparent` | Painted base, blended | — | Shadow and view-light bias | Glow | — | Slot-specific tint alpha |
| `C-Face` | Skin, normally opaque | Local correction | Shadow bias | — | — | Local face light, vertex rim |
| `C-Hair`, `C-Hair-Transparent` | Hair color, opaque or blended | Local correction | Shadow bias | Glow | — | Direction RGB and gate A in `_HairSpecTex` |
| `C-Simple`, `C-Simple-Transparent` | Base, opaque, cutout or blended | — | — | — | — | Simpler shading, no ambient probe |
| `C-Transparent-ST` | Blended base | Shadow input 0 | Shadow input 1 | Opacity scale | — | `_MaskRtoG` interpolates R → G |
| `C-Weapon`, `C-Weapon-NoOutline` | Painted RGB, opaque | — | — | — | — | `_SourceTex` R highlight, G light reduction, B/A unused |
| `C-Halo_UnlitTextured` | Unlit RGB, A in blend mode | — | — | — | — | Optional keyed glow |
| `C-Halo_Simple` | No texture | — | — | — | — | `_SimpleBaseColor` |
| `C-Eyebrow`, `C-Eyebrow-OneColor` | Tinted RGB or a solid color | — | — | — | — | Textured alpha or solid tint alpha if blending, independent of face shadows |
| `C-EyesMouth` | Existing static expression | — | — | — | — | `_MouthTileTex` is an atlas, outside the reconstructed passes |

### 1. Paint the base and coverage

- **`_MainTex.R/G/B`** store the red, green and blue components of unlit paint. Sample flats rather than a screenshot with lights. Paint patterns, small seams and stable color variation. Keep shine, dynamic shade and cast shadows out of this layer. Preserve color beneath A = 0. Extend RGB into transparent margins to prevent dark fringes.
- **`_MainTex.A`** is a separate scalar. For opaque Layer4, changing A alone does not select skin, change the palette or create a hole. For a new opaque-only atlas, 255 is a convenient starting value. Preserve the actual channel for shared or extracted maps. Test a fully opaque area and a fine border in every consuming slot.
- **Blending** normally uses `Main.A × _Tint.a`. For lenses, start with a white alpha plane and tune tint alpha. For lace, paint partial coverage in A. Do not turn a whole outfit transparent when a separate panel uses the same atlas. Textured brows use the original A. Solid brows and the untextured halo use their own color alpha where applicable. Weapons are opaque.
- **Cutout** compares the sampled main A with `_Cutoff` before tint. Values below the threshold disappear. Use `"keywords": ["_CHAR_CUTOUT_MODE"]` with a supported cutout pass and set `_Cutoff` explicitly. Paint a hard silhouette, dilate RGB, then check both close and distant views. For an authored blend choose the transparent variant or supported `_SrcBlend=5` and `_DstBlend=10`. Record `_ZWrite` separately. A depth write does not imply an opaque surface.
- **Expressions.** The existing static atlas compositing path uses `_MouthTileTex.R/G/B` as colored artwork and A as tile coverage over verified skin. Preserve grid dimensions, tile selection, padding and UV placement. Keep the original eyes and mouth when the patch is ambiguous. The renderer can light an existing packed static expression with a unique face. There is no expression controller or runtime tile animation here.

### 2. Paint the linear mask one plane at a time

Begin with separate 8-bit grayscale layers. A working Layer4 swatch is `(0,128,0,32)`. It addresses set 0 and is only a starting point. Use Non-Color with independent channels. Do not paint an ORM map or let an editor erase RGB when alpha is low.

| Plane | How to paint and verify |
| --- | --- |
| **R** | Start black. For an inline shader, paint brighter strokes on intended interior seams. Line strength also depends on `_InlineAmount`, `_InlineTint`, shadow, rim and view response. For face or hair, test the sign of `_AdjustiveFaceShadow` or `_AdjustiveHairShadow` with a small white patch. Positive values move the patch toward light with positive sensitivity. Zero disables that correction. For ST, use midgray on whichever planes control shadow. |
| **G** | Start near 128/255. With positive `_MaskGSensitivity`, raise G for roots, occluded folds or permanent dark accents and lower it on exposed planes. Try a few byte levels at a time and inspect another angle before widening the stroke. The slope changes sign for negative sensitivity. It vanishes at zero. |
| **B** | Start black on general and hair materials. Paint selected luminous marks lighter. The added term is `B × _GlowStrength × _GlowTint.rgb`. A zero strength disables it. Face ignores B. For ST cloth, start at 255 for full coverage with the starter settings and lower B on sheer regions. |
| **A** | Use one solid Layer4 ID per region. Fill the UV island and pad its edges. Sample the actual material palette to identify skin, fabric and trim. Other mask branches ignore A. Keep existing bytes if a different slot shares the atlas. |

| Layer4 set | Bytes (inclusive) | Suggested interior byte |
| --- | --- | --- |
| 0 | 0–63 | 32 |
| 1 | 64–127 | 96 |
| 2 | 128–191 | 160 |
| 3 | 192–255 | 224 |

A filtered sample exactly equal to 0.25, 0.50 or 0.75 selects **no** set. Avoid smooth ID gradients. Test the boundary after filtering. Use island separation and padding when unrelated swatches touch. `alphaBands` counts the entire atlas, including unused space. It does not count visible material area.

For set `i`, shadow RGB is `(_ShadowTintR4[i], _ShadowTintG4[i], _ShadowTintB4[i])`. The same index selects threshold, rim width and strength, base brightness, offset, direct and grazing powers and strengths, and view edge. Set IDs have no fixed anatomical meaning. Two islands can share a color and need different parameter sets.

For body, general, face, hair and ST, let `sat(x)` clamp to [0,1]. `N` is the surface normal and `V` points toward the viewer. `L` is the stage direction, except for the independent face-light test. The correction coefficient `k` is zero outside face and hair.

```text
C = G                                      ordinary mask
C = R + (G - R) * _MaskRtoG                ST mask
bias = (1 - 2*C + R*k) * _MaskGSensitivity
margin = dot(N,L) + 0.77*dot(N,V) + bias - threshold - stageShift
shadow = sat(-margin * ramp)
ramp = 10 for general and body, 2 for face, 20 for hair and ST
```

Simple uses the 20 ramp with zero mask bias. For ST, the opacity calculation is independent of that bias.

```text
scale = sat(sat(B - _SeeThroughTransparency) /
            max(_SeeThroughSmoothness, 1e-8) + _SeeThroughMinValue)
opacity = Main.A * _Tint.a * scale
```

Increasing B raises the scale until saturation. A larger minimum retains more fabric. A larger positive smoothness spreads the transition. Check the layer hidden, at target opacity and fully opaque, including its back side. The minimum applies before multiplication by main and tint alpha.

### 3. Paint hair direction and highlight width

Use `_HairSpecTex` as independent linear RGBA data. In a renderer-local unit vector `d`, R stores X, G stores Y and B stores Z. Encode each component as `round(255 × (d+1)/2)`. A local +X direction gives approximately (255,128,128). Three midgray components give an unstable near-zero direction. A tangent-space normal or a grayscale gloss map cannot replace these three channels.

1. Find the mesh's actual renderer axes. Draw a few guide directions across a lock in that basis. Start with a small region and test a front and three-quarter view before painting the whole atlas.
2. Normalize each intended direction, encode it and paint continuous variations along the hair flow. Avoid interpolating between opposite vectors through midgray. Split a UV island when mirrored hair needs independent directions. Retain RGB on both sides of a zero-alpha region.
3. Paint A separately. Start low to restrict the band, then raise it selectively. **Higher A lowers the gate `1-A` and makes a highlight easier to see.** Keep the reference's range and gradients. Stretching to full contrast changes where the band appears. Check one-byte adjustments before editing the whole texture.
4. Verify the light and view response. A high A alone cannot light a shaded strand. With `p = 2 × RGB - 1`, the alignment is `dot(p,_SpecDirMultiplier) + dot(normalize(world(p)),H)`. `H` is the light/view half vector. The upper and lower curves give an asymmetric peak. The response is `max(peak - (1-A), 0) × _SpecStrength × sat(5 × margin - 0.5)`. Check the signed direction, then `_SpecTopMultiplier`, `_SpecTopLeveler`, `_SpecBotArea` and `_SpecBotMultiplier` before changing intensity.

### 4. Paint weapon controls and keyed glow

Preserve the source sampler and color space of `_SourceTex`. Some sources decode RGB through sRGB. For a new linear map, start with `(0,128,0,255)` and inspect both R and G independently.

| Plane | Control and paint test |
| --- | --- |
| **R** | `sat((R × dot(N,V) - _LightValue) × _LightStrong)` drives the reflection. Paint raised values on reflective edges, black on matte grips. Check `_SpecStrong` and `_SpecColor` before widening the band. |
| **G** | The light term subtracts `sat(2G - 1 - _ShadowThreshold)`. High G can **reduce light** above that threshold. Increase it on recesses only where the reference supports this. The shader clamps the resulting light coverage after multiplying by `_ShadowStrong`. |
| **B** | Unused in this pass. Leave it unchanged on an existing map. Zero is suitable for a new one. |
| **A** | Unused in this pass. Preserve independent data. Use 255 for a new map unless another consumer needs it. |

The weapon compares the normal with `normalize(V + _FakeLightDir)`. The default camera and light path computes both angular terms on vertices, then interpolates. A changed fake light can use a surface calculation. On the textured halo and weapon, `_GLOW_0` selects an RGB color key. Paint the key color only where intended, then adjust `_GlowMaskColor0`, `_GlowStrictness0`, `_GlowTint0` and `_GlowStrength0`. Inspect similar colors elsewhere on the atlas.

### 5. Keep the mesh and shading compatible

- **UV sharing.** Overlap solid regions only when every shared sample agrees, including Layer4 ID, shadow correction, highlight direction, coverage and lettering. Preserve separate slots for different culling, transparency, palettes or samplers. Check the original split normals and deformed pose. Do not model a crease just because a mask changes.
- **Rim.** Preserve the vertex color A. It scales the rim on supported materials. Vertex RGB is not a general shadow mask here. On a new mesh, start at full weight and taper toward corners or seams that should not glow. Turn the model before changing `_RimAreaMultiplier`, `_RimAreaLeveler` and `_RimStrength`.
- **Outline.** Use the OL mesh's dedicated `TANGENT.xyz` after confirming positions, normals, UVs, colors and oriented triangles per submesh. A normal UV tangent can point elsewhere. Direct or reordered matches are recorded. A missing or ambiguous match uses a normal approximation. Authored meshes can supply `ba_ol_axis` (point vector, object coordinates) and `ba_ol_alpha` (float). Otherwise the tool uses normals and vertex A, or weight 1 if absent. Keep `_OutlineTint` only on intended material rows. Compare with width zero. Do not count this temporary shell toward the geometry budget.
- **Neck.** Read a skin texel on the body and one on the face. Compare unlit RGB, the selected body palette triplet and face `_ShadowTint` first. Then compare thresholds, green sensitivity, red correction, face axis and normals. Hold the light fixed and move the camera. Two matching tints can still give a visible transition.
- **Hat and back.** Check a suspicious patch in the flat, game and zero-width renders. Inspect the frontmost triangle and the next layer before repainting. Repair interpenetration on the approved model, keeping reference meshes unchanged. The measured face uses its own `_ShadowLightDir`. A real-time hat shadow is not injected. View light, rim, ambient, two-sided tint and glow can all remain visible after removing a scene lamp.

## Check and pack the paint

All commands below return JSON. Keep outputs on new paths. Run `split` on an RGBA map, edit the grayscale files in a private copy, then use `pack`. A constant 0–255 can replace any individual plane. Use `--size W H` if all four are constants. An RGB input only has three planes.

```sh
python scripts/game_maps.py inspect work/example/paint/01_MaskTex.png
python scripts/game_maps.py split work/example/paint/01_MaskTex.png work/example/planes
python scripts/game_maps.py pack work/example/paint/revised.png --r work/example/planes/R.png --g work/example/planes/G.png --b work/example/planes/B.png --a work/example/planes/A.png
python scripts/game_maps.py direction 0.2 0.8 -1
python scripts/game_maps.py probe work/example/paint/materials.json Coat --uv 0.42 0.61
python scripts/game_maps.py check work/example/reference/shader-inputs.json --source work/example/reference/sample_winter.blend
```

Update the authored slot to point to the revised PNG. Do not replace a hashed reference file. `pack` reads back and compares bytes. Inspect `ranges`, `nonblackUnderZeroAlpha` and `alphaNearBoundaries` before and after. `probe` uses Blender UVs with the origin at bottom left. It reports the nearest RGBA bytes, the filtered sample after the recorded transfer, selected palette, bias and pre-composite coverage. It does not infer the surface normal, actual illumination or final pixel. Compare the **same** marked UV across revisions, including both sides of a seam.

## Verification and limits

Run `python -m unittest discover -s tests -v` and `python tests/blender_smoke.py --blender blender`. The latter builds synthetic inputs without a game installation. Verify the native copy from a fresh folder. Check the actual shader table and review the images. A clean command exit alone cannot establish a visual match.

These are measured static desktop approximations. The operating target is EEVEE, Standard, square pixels and uniform object scale. Bilinear maps use four level-zero taps, decoding sRGB once per texel with 1/256 filter weights. Nearest maps remain nearest. The export uses decoded PNGs. Compressed texture rounding can shift a highlight by a byte. Additional dynamic lights, post-processing, runtime expression changes, dither variants, exact transparent depth ordering, animation and full engine parity are outside this check. Record unresolved layers or unsupported passes explicitly.
