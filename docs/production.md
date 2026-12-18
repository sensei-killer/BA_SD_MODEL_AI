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
| How should it be built? | Permitted game models with similar construction | Apply the [modeling rules](modeling.md). Identify the reference part, how it works, and what needs to change. |
| What color is it? | Approved flat-color views and source swatches | Use the design to resolve color drift. Keep generated lighting out of the base color. |
| What sets the proportions? | One measured game model and any intentional design changes | Preserve joint placement, head size and limb proportions. Check the fit against a shared body when available. |
| What sets the outfit shape? | Design, aligned shaded views and silhouettes | Check side depth and rear construction against the design. |
| What is hidden? | Several views, then optional generated geometry | Treat the generated FBX as a spatial hypothesis. Record guesses about unseen surfaces. |

For an outfit, establish a preservation list and a change list. Record face and body landmarks in a common pose. Compare the eye line, chin, head width, shoulder width, and body height in normalized image coordinates. Preserve the source rig and expression behavior when compatibility is required and reuse is permitted.

For an outfit change, use the authorized source armature as the starting point. Preserve the joint names, parents, local rest transforms, and useful deformation helpers. Fit new clothing around that skeleton and check transferred weights during motion. Record any new accessory bones separately. Use the actual hip, knee, and ankle origins for alignment. Imported bone display lengths may be arbitrary. Check the rest pose separately from the current animated frame.

Choose comparable characters by proportions, outfit complexity, and intended use. Inspect several examples when available. Measure triangle counts by component, mesh boundaries, UV islands and overlap, atlas sizes, material slots, alpha handling, skin influences, and joint loops. Compare like with like. Count detachable parts separately and state whether hair and head accessories contribute to height. Derive ranges from the observed samples. Label a one-model estimate as such. Never present an inferred budget as an official studio standard.

## 3. Prepare the base and matched turnarounds

1. Run the [model study](tools.md#study) on a working copy or open a clean Blender scene. Resolve missing textures from nearby files. Inspect color, mask, and alpha channels before assigning them. Look for alternate bodies, overlapping costumes, and cutscene props. Compare low-resolution previews of plausible sets and render only one outfit. Keep a neutral pose with visible hands and separated limbs.
2. Use orthographic cameras. Define front by the face and **left by the character's anatomical left**. The left camera looks at the character's left side. Confirm orientation with an asymmetric feature. Record camera transforms, pose, scale, and ground line.
3. Center the same body axis in all views. Fit the largest projected extent across all three cameras. Allow room for worn details. Exclude separate props and floating parts from the scale guide. Leave visible clearance, use one scale, and align the feet. Do not independently zoom each view.
4. Use a 16:9 canvas with three equal columns in the order **front, left, back**. A convenient default is 3072 x 1728 with three 1024 x 1728 panels. Keep labels, dividers, extra poses, and background shadows off the generation inputs.
5. Follow the [turnaround skill](../.agents/skills/ba-sd-turnarounds/SKILL.md) before generating images. For an outfit, use the original character. For a new character, select one suitable game model for proportions. Prepare a [clean scale sheet and a separate review overlay](tools.md#proportion-guides). Verify landmarks and adjust for intentional differences such as heel height. If no comparable model is available, mark the fallback measurements as provisional.

### Generate one design in two treatments

Generate the [four editable prompts](../templates/turnarounds/) locally with the verified job measurements. Use a new output directory. Omit `--brief` to start from the design images alone.

```sh
python scripts/turnaround.py prompts work/sample/guide/targets.json work/sample/prompts --brief work/sample/brief.json
```

The agent prepares the optional private JSON from the approved design and observed drift. Use short English instructions. Each field is optional.

```json
{
  "identity": "Keep the straight upper eyelids and amber pupils.",
  "outfit": "Keep the shorter left sleeve and the woven pattern along the hem.",
  "exclude": "Leave out the detachable lantern.",
  "repair": "Lower the fingertips in all three views. Keep the shoe baseline fixed.",
  "material": "Round the sleeves. Preserve the flat woven motif."
}
```

| Prompt | Image 1 | Image 2 |
| --- | --- | --- |
| `flat.txt` | Design | Clean game turnaround |
| `repair.txt` | Flat sheet with an observed error | Same clean game turnaround |
| `shaded.txt` | Checked flat-color master | One sheet of material close-ups |
| `shaded-reference.txt` | Same checked flat-color master | Same sheet of material close-ups |

**Use exactly two input images for every shaded turnaround, including the first attempt and every retry.** Choose either `shaded.txt` or the shorter `shaded-reference.txt` for a single edit. Always return to the checked flat master for a retry so shading does not accumulate. Compare the eye shape, pupils, mouth and directional prints with the design at each check. The tool writes text only.

When compositing a pose guide, keep the head, torso, and legs in the same camera space. Compare the projected joint origins with the guide and the resulting sheet. A knee can bend naturally in the source while the whole leg is displaced in the composite. Correct the misplaced layer, keep the measured bend, and never infer the exact joint position from the outline of loose pants.

First establish the **flat-color master**. Retain authored color details, linework, and intentional painted accents. Exclude scene lighting, cast shadows, highlights from the light rig, and ambient occlusion. For renders, use an unlit color path that preserves transparency.

**Check the flat sheet before shading.** Overlay the measured targets at one scale. Compare soles and main crown, then eyes, chin, joint heights, shoulder width, fingertip span and leg sections. Inspect the profile for depth. Repair local errors in the affected views. If the same error appears across views, fix the flat sheet first. Never infer a hidden joint from a cuff or pass a sheet on silhouette agreement alone.

Derive the **shaded modeling reference** from that checked master. Aim for a painted figure with a soft satin finish. Lock the silhouette, pose, camera, seams, palette, accessory count, and face. When rendering an existing model locally, use the same scene and cameras for both treatments. For an image edit, lock the design and layout to Image 1. Use the material close-ups in Image 2 only for surface finish.

| Surface | What should be visible | Watch for |
| --- | --- | --- |
| Hair | Broad highlights following the existing locks, with soft separation at overlaps | Stripes, white streaks, or invented grooves |
| Face and skin | A gentle transition around cheeks and chin, with readable eyes and mouth | Decal borders, hollow eyes, and waxy hot spots |
| Clothing | Matte fabric, the intended sleeve volume, and visible garment edges | Gloss that obscures the print, invented folds, or painted motifs modeled as relief |
| Accessories | Small, controlled highlights and local contact shadows | Black halos around parts or highlights that erase the silhouette |

Inspect the three views at full size and at thumbnail size. An edge that appears only in the shaded version might be a material boundary. Confirm it in the flat version or source mesh before modeling a new seam.

#### Example design instruction

For a new character, replace the brackets with the checked text from `proportions.txt` and the design details. For an outfit, explicitly preserve the original character's face and approved features.

> Create one orthographic 16:9 sheet. Image 1 defines the character and outfit. Use Image 2 only for framing, pose and proportions. [Measured targets.] Use three equal columns in order from front to anatomical left profile to back. Center the body in each column. Keep all soles aligned. [Identity, outfit, asymmetry and any intentional differences.] Leave out the other character's features. Return flat local colors on white with clear margins and no guides, shadows or labels.

#### Example correction instruction

> Edit the 16:9 flat sheet in Image 1. Use Image 2 only for proportions. Keep [verified features and anchors] fixed. Correct [specific drift] to [measured targets] in every affected view. Preserve identity, clothing, colors and camera placement. Return the corrected sheet only.

#### Example material instruction

Supply the checked flat master as Image 1. For Image 2, crop details such as hair, cheeks, a sleeve edge and overlapping fabric from permitted references. Combine them into one image without full figures, text or camera guides. Keep the clean game scale sheet for the flat and repair steps.

> Edit the 16:9 flat master in Image 1 in place. Preserve its three orthographic views, margins, silhouette, pose, expression, seams and colors. Keep white space above the highest accessory and below every sole. Use the material close-ups in Image 2 only for highlight width, shading contrast, edge thickness and contact shadows. Ignore the sample layout, character features, clothing and motifs.
>
> Use a colored MatCap with a broad studio key and soft fill. Let soft satin highlights follow the hair masses. Round the cheeks and limbs. Keep fabric matte and printed details flat. Follow the selected garment reference. Add cloth relief only where the design or reference shows it, with smooth fabric between localized changes. Show short contact shadows at overlaps. Keep depth visible at thumbnail size without heavier outlines. Return only the complete shaded sheet. No zoom, crop, added seams, props, text or ground shadow.

Check the shaded sheet against the same game targets and the flat master. A clipped tip cannot be recovered by padding. Restore it from a verified matching view or request a correction, then check again. Overlay the two outputs and inspect face, hem, cuffs, hair tips, floating parts, and ground line. Compare front and back for consistent left/right details. Repair drift before proceeding. A convenient filename or a claimed 16:9 ratio does not establish the actual layout. Inspect borders and gutters. For irregular sheets, locate each full silhouette, recenter with padding at a shared scale, and verify the seams before splitting. Keep the original.

Check a face close-up against the identity reference, even when the silhouettes match perfectly. An exported atlas can lack a runtime mouth, eye layer, or expression. Recover the intended detail from an approved reference in a working copy when possible. Record any reconstruction and keep the original untouched.

## 4. Evaluate optional 3D drafts

If existing drafts already answer the construction questions, keep them and record which dimensions to correct during modeling. Regenerate only for a specific missing view or shape that improved inputs could resolve. Repeating an unchanged sheet can reproduce the same proportion error.

Split the verified shaded sheet into `front.png`, `left.png`, and `back.png`. Keep the flat sheet for painting. Check the selected provider's actual view labels and accepted inputs. Do not mirror a left view into a right view for an asymmetric character.

For Tripo Smart Mesh P2, check the Studio website and any authorized connector separately. In Studio, use **Multi-view Images to 3D** for one subject seen from several directions. The batch image tool treats images as separate inputs. In the selected mode, inspect **Number of Generation**, **Customize Poly Counts**, the total on the Generate button, and the sharing setting. Recheck after all uploads. Use the highest useful candidate count at the same approved cost when privacy and other requirements match. A connector with a single face limit and no count selector cannot guarantee the website's batch. Do not substitute multiple paid requests for a single batch.

Base the budget on comparable visible parts. Convert a triangle target to an approximate quad target by dividing by two. Keep one candidate close to the measured reference and use other available slots to test lower or higher detail. Record the actual polygon mix and triangulated count after import. Save every returned model ID. If results appear to be missing, reconcile the original task, associated assets, and usage history before considering another charge.

To evaluate a material change, compare both input sets on the same service and version when authorized. Keep pose, camera, resolution, settings, and seed fixed where supported. Judge the untextured meshes from the front, side, back, and an unseen angle. Check for fused layers, missing pieces, and grooves copied from highlights. A clearer preview alone does not establish that reconstruction improved.

Use authorized Hunyuan 3D or Tripo access when it adds value. If both are available within budget, compare their results using the same views. Save the input hashes, job ID, settings, original output, and an FBX working copy when conversion is needed. Check job status before resubmitting. Never repeat a charge just because a request timed out.

Align each draft by ground plane, scale, and orientation. Compare silhouettes, facial proportions, separated parts, fused limbs, back details, and asymmetry. Select the useful regions or discard the draft. A visually convincing draft still needs an independent topology, UV, and rig assessment. If neither service is available, use the approved views to model directly. If an image tool is also unavailable, present annotated source renders or a design study and identify the missing views in the plan.

## 5. Ask for one decision

Fill out [the plan](../templates/plan.md). Show the proposed interpretation, any missing evidence, measurable targets, local fallback, and authorization limits together. Resolve feedback in the plan before production. Once approved, continue through the remaining work and verification without routine sign-offs.

## 6. Build to the approved targets

Follow the [modeling rules](modeling.md) for each part and revision. Inspect the equivalent game mesh first. Check the silhouette up close and at gameplay size before detailing. Resolve visible defects in the rest model with wireframe, untextured, and unlit views before testing poses.

Run a [model audit](model-audit.md) on the main forms and again where the construction changes. Record which design feature controls the silhouette, what the original mesh does beneath it, and how the build differs. Use local comparisons for the face, hair, garment openings and other high-risk connections. If a sheet and an earlier numeric target disagree, show both measurements and check the approved design before moving the mesh.

- **Editable and game versions.** Use a common origin and rig for both versions. When merging, preserve part boundaries, corner normals, UVs, and weights. Check how straps fit with each outfit. For switches that depend on Blender, export each supported combination as a separate FBX.
- **Textures and materials.** Paint from the flat master. Check atlas padding, mip levels, masks, transparency, and expression layers. Reproduce the approved expressions in the target renderer. Provide exportable alternatives for Blender-only effects.
- **Game render.** When the target needs the measured desktop appearance, run the separate native game render after the clean export. Use the channel matrix in [game-shader.md](game-shader.md). Keep the ordinary FBX acceptance and the game appearance check as separate results.
- **Rig and iteration.** Preserve the approved rest pose, hierarchy, names, and units. Normalize weights and remove stray influences. Save private checkpoints. After editing topology, recheck UVs and weights. After scaling, recheck the rig and exports.

Run the [acceptance checks](acceptance.md), fix failures, and repeat affected tests. Keep work in progress separate from the verified delivery.
