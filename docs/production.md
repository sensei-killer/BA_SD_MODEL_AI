# Character production guide

This guide describes the work the agent owns. The numbered sections organize the work. The user reviews only the production plan.

## 1. Turn a loose folder into a brief

Start from the design or description. Determine whether this is an outfit for an existing character or a new character. Search only the folders made available for the job. Keep original paths intact and write derived files under a private job root.

| Private folder | Contents |
| --- | --- |
| `input/` | Inventory, hashes, relative paths, source roles, and reuse permissions |
| `study/` | Temporary Blender scenes, benchmark measurements, and base renders |
| `views/` | Flat and shaded sheets, individual views, alignment checks, and prompts |
| `drafts/` | Optional generated meshes, service job IDs, settings, and comparisons |
| `plan/` | Proposed revisions and the approved scope |
| `build/` | Recoverable production files and test scenes |
| `delivery/` | Clean final package and verification report |

Inspect images, materials, geometry, rest poses, and skeletons. Group each model with its textures. A filename is a clue, not proof of identity. Deduplicate identical files. Check existing outputs against source hashes, settings, and tool versions before reusing them.

Use an available model directly. For a missing same-character reference, [extract the selected base](tools.md#optional-character-lookup) into the private study folder if an authorized local index is available. Check the character, costume, halo, and expression layers in a preview. For a style-only brief, work from the design and permitted benchmarks without consulting a game index.

If only a design is available, infer a provisional base from the design and any permitted style references. Mark unobserved details as estimates. For an exact outfit match, explain which traits remain unverifiable without a same-character reference. Do not silently switch characters.

## 2. Decide which reference controls each feature

| Question | Primary evidence | How to resolve a conflict |
| --- | --- | --- |
| Who is this? | Same-character model and close-ups | Preserve facial landmarks, head volume, eye spacing, and signature features unless the brief changes them. |
| What is new? | Approved design and written brief | Follow the outfit, accessories, layering, and intentional asymmetry. Preserve the wearer's left and right. |
| How should it be built? | Comparable game-ready models | Measure topology, material splits, texture density, rig hierarchy, and deformation choices. |
| What color is it? | Approved flat-color views and source swatches | Use the design to resolve color drift. Keep generated lighting out of the base color. |
| What is the shape? | Aligned shaded views and silhouettes | Check side depth and rear construction against the design. |
| What is hidden? | Several views, then optional generated geometry | Treat the generated FBX as a spatial hypothesis. Record guesses about unseen surfaces. |

For an outfit, establish a preservation list and a change list. Record face and body landmarks in a common pose. Compare the eye line, chin, head width, shoulder width, and body height in normalized image coordinates. Preserve the source rig and expression behavior when compatibility is required and reuse is permitted.

For an outfit change, use the authorized source armature as the starting point. Preserve the joint names, parents, local rest transforms, and useful deformation helpers. Fit new clothing around that skeleton and check transferred weights during motion. Record any new accessory bones separately. Use the actual hip, knee, and ankle origins for alignment. Imported bone display lengths may be arbitrary. Check the rest pose separately from the current animated frame.

Choose comparable characters by proportions, outfit complexity, and intended use. Inspect several examples when available. Measure triangle counts by component, mesh boundaries, UV islands and overlap, atlas sizes, material slots, alpha handling, skin influences, and joint loops. Compare like with like. Count detachable parts separately and state whether hair and head accessories contribute to height. Derive ranges from the observed samples. Label a one-model estimate as such. Never present an inferred budget as an official studio standard.

## 3. Prepare the base and matched turnarounds

1. Run the [model study](tools.md#study) on a working copy or open a clean Blender scene. Resolve missing textures from nearby files. Inspect color, mask, and alpha channels before assigning them. Look for alternate bodies, overlapping costumes, and cutscene props. Compare low-resolution previews of plausible sets and render only one outfit. Keep a neutral pose with visible hands and separated limbs.
2. Use orthographic cameras. Define front by the face and **left by the character's anatomical left**. The left camera looks at the character's left side. Confirm orientation with an asymmetric feature. Record camera transforms, pose, scale, and ground line.
3. Center the same body axis in all views. Fit the largest projected extent across all three cameras, including hair and floating accessories. Leave visible clearance, use one scale, and align the feet. Do not independently zoom each view.
4. Use a 16:9 canvas with three equal columns in the order **front, left, back**. A convenient default is 3072 x 1728 with three 1024 x 1728 panels. Keep labels, dividers, extra poses, and background shadows off the generation inputs.
5. Render the base character and prepare a clean base image if none exists. Give the image tool the base image, base turnaround, and new design, each with its role stated. A service such as Nano Banana may be used when available and authorized. A local paint or render pass can serve the same role.

### Generate one design in two treatments

When compositing a pose guide, keep the head, torso, and legs in the same camera space. Compare the projected joint origins with the guide and the resulting sheet. A knee can bend naturally in the source while the whole leg is displaced in the composite. Correct the misplaced layer, keep the measured bend, and never infer the exact joint position from the outline of loose pants.

First establish the **flat-color master**. Retain authored color details, linework, and intentional painted accents. Exclude scene lighting, cast shadows, highlights from the light rig, and ambient occlusion. For renders, use an unlit color path that preserves transparency.

Derive the **shaded modeling reference** from that master. Aim for a painted figure with a soft satin finish. Lock the silhouette, pose, camera, seams, palette, accessory count, and face. Render the same scene twice or edit the flat master in place. Use any additional material example only for its surface treatment. Its character, clothing, typography, background, and view order have no authority over the design.

| Surface | What should be visible | Watch for |
| --- | --- | --- |
| Hair | Broad highlights following the existing locks, with soft separation at overlaps | Stripes, white streaks, or invented grooves |
| Face and skin | A gentle transition around cheeks and chin, with readable eyes and mouth | Decal borders, hollow eyes, and waxy hot spots |
| Clothing | Matte folds, sleeve volume, and the thickness of collars and hems | Gloss that covers the print or turns a flat motif into relief |
| Accessories | Small, controlled highlights and local contact shadows | Black halos around parts or highlights that erase the silhouette |

Inspect the three views at full size and at thumbnail size. An edge that appears only in the shaded version might be a material boundary. Confirm it in the flat version or source mesh before modeling a new seam.

#### Example design instruction

> Use the base portrait for identity, the base turnaround for proportions and pose, and the design for the outfit. Draw the same character from the front, the character's left, and the back. Keep the feet aligned and the whole silhouette inside each column. Preserve every asymmetric detail on its original side. Use flat local colors, a plain background, and no labels.

#### Example material instruction

> Give this exact turnaround the soft satin finish of a painted collectible figure. Use broad highlights that follow the existing hair locks, smooth skin with gentle cheek and chin shading, and matte fabric with readable folds. Add short, soft contact shadows where parts meet, especially beneath the bangs, around the collar, and along overlapping layers. Keep eyes, mouth, patterns, colors, and every contour in place across all three views. Keep the pose, camera, framing, and background unchanged. Avoid hard cast shadows, mirror reflections, extra grooves, outlines, text, and new details.

Overlay the two outputs and inspect face, hem, cuffs, hair tips, floating parts, and ground line. Compare front and back for consistent left/right details. Repair drift before proceeding. A convenient filename or a claimed 16:9 ratio does not establish the actual layout. Inspect borders and gutters. For irregular sheets, locate each full silhouette, recenter with padding at a shared scale, and verify the seams before splitting. Keep the original.

Check a face close-up against the identity reference, even when the silhouettes match perfectly. An exported atlas can lack a runtime mouth, eye layer, or expression. Recover the intended detail from an approved reference in a working copy when possible. Record any reconstruction and keep the original untouched.

## 4. Evaluate optional 3D drafts

Split the verified shaded sheet into `front.png`, `left.png`, and `back.png`. Keep the flat sheet for painting. Check the selected provider's actual view labels and accepted inputs. Do not mirror a left view into a right view for an asymmetric character.

For Tripo Smart Mesh P2, check the Studio website and any authorized connector separately. In Studio, use **Multi-view Images to 3D** for one subject seen from several directions. The batch image tool treats images as separate inputs. In the selected mode, inspect **Number of Generation**, **Customize Poly Counts**, the total on the Generate button, and the sharing setting. Recheck after all uploads. Use the highest useful candidate count at the same approved cost when privacy and other requirements match. A connector with a single face limit and no count selector cannot guarantee the website's batch. Do not substitute multiple paid requests for a single batch.

Base the budget on comparable visible parts. Convert a triangle target to an approximate quad target by dividing by two. Keep one candidate close to the measured reference and use other available slots to test lower or higher detail. Record the actual polygon mix and triangulated count after import. Save every returned model ID. If results appear to be missing, reconcile the original task, associated assets, and usage history before considering another charge.

To evaluate a material change, compare both input sets on the same service and version when authorized. Keep pose, camera, resolution, settings, and seed fixed where supported. Judge the untextured meshes from the front, side, back, and an unseen angle. Check for fused layers, missing pieces, and grooves copied from highlights. A clearer preview alone does not establish that reconstruction improved.

Use authorized Hunyuan 3D or Tripo access when it adds value. If both are available within budget, compare their results using the same views. Save the input hashes, job ID, settings, original output, and an FBX working copy when conversion is needed. Check job status before resubmitting. Never repeat a charge just because a request timed out.

Align each draft by ground plane, scale, and orientation. Compare silhouettes, facial proportions, separated parts, fused limbs, back details, and asymmetry. Select the useful regions or discard the draft. A visually convincing draft still needs an independent topology, UV, and rig assessment. If neither service is available, use the approved views to model directly. If an image tool is also unavailable, present annotated source renders or a design study and identify the missing views in the plan.

## 5. Ask for one decision

Fill out [the plan](../templates/plan.md). Show the proposed interpretation, any missing evidence, measurable targets, local fallback, and authorization limits together. Resolve feedback in the plan before production. Once approved, continue through the remaining work and verification without routine sign-offs.

## 6. Build to the approved targets

- **Form and mesh.** Block in the main masses and compare the silhouette at both close-up and gameplay scale. Refine face and hair, then clothing layers and small details. Put loops where joints move and geometry where it affects the outline. Separate rigid and deforming parts deliberately. Check shading normals and intersections.
- **Removable items.** Give independently removable items separate objects that share the character's origin and rig. Finish every newly exposed surface, including hair under hats and inner layers under outerwear. Keep straps and fasteners with the item they belong to. Check how each item fits with and without neighboring layers.
- **UVs and paint.** Place seams behind visible edges. Match measured texture density and atlas organization. Preserve unique UV space for asymmetric details. Document deliberate stacking. Paint from the flat master, inspect mip levels and edge padding, and keep masks separate from display color.
- **Materials and expression.** Identify how the reference handles face changes, eyes, hair, transparent edges, and floating details. Reproduce the approved behavior in the target renderer. Supply an export-compatible fallback for Blender-specific effects.
- **Rig and weights.** Match approved hierarchy, rest transforms, units, and naming. Fit the skeleton to the body, normalize weights, remove stray influences, and test garment motion and attachments. Check expressions and extreme poses from more than one angle.
- **Iteration.** Save checkpoints privately. Render, inspect, correct, and retest. Recheck dependent work after each correction. A topology change can invalidate UVs and weights. A scale change can invalidate the rig and export.

Finish with the [acceptance checks](acceptance.md). Deliver the verified files together and keep work-in-progress artifacts separate.
