# Blue Archive SD character modeling

**Inspect the original construction first.** For every modeling problem or revision, find the closest comparable part on an authorized Blue Archive game model. Inspect how it works before choosing a solution. Adapt that construction to the approved design. If the first example is inconclusive, check another available model. Invent only the minimum needed where the references give no answer, and label that detail as an inference.

## Work from the outside in

1. Match the main crown, chin, eyes, hands and soles in one common frame. Check the front, profile and back against the aligned design. Keep headwear, hair ornaments and props separate from body measurements. Review limb widths and side depth even when the head ratio matches.
2. Compare large masses in clay at gameplay size and from an angle the design does not show. Trace the contour from temple through cheek to jaw, from crown through nape to tips, and from shoulder through cuff to hand. Establish where each mass turns, overlaps, narrows or opens before adding small details.
3. Inspect the actual joins and their neighbors with the [model audit](model-audit.md). Pick the same landmark, scale and viewing angle as the reference. Use a second section or a view from below when a cover hides a gap. Fix the form before using paint to describe it.
4. Recheck the affected views on the resting mesh. Once visible rest defects are resolved, test the relevant movement and reset. Recheck the reopened file and the imported export. Keep a private record of the observation, decision, comparison and remaining uncertainty.

## Core rules

- **Design.** Check silhouettes, accessory size, and left/right placement against the latest annotations and original front and back views. Treat generated images and meshes as secondary references.
- **Evidence.** Keep a short private note naming the reference part, the [construction you inspected](tools.md#study), and how you adapted it. Compare both parts at the same scale and angle.
- **Proportions.** Use the [measured turnaround](../.agents/skills/ba-sd-turnarounds/SKILL.md) to check the head, body and limbs before generation and again on the resting rig after export.
- **Topology follows construction.** Match the nearest game part's edge flow, face area, and transitions. Preserve its design-relevant silhouette, cuff or hem profile, overlaps, and bending surfaces before optimizing. Editable quads are fine. Check the final diagonals.
- **Counts guide review, not deletion.** Triangle and loop counts are local comparison evidence, not universal limits. Do not omit a cuff, return, seam, or supported fold to satisfy an estimate. Simplify broad or hidden surfaces only after the visible construction still reads and works.
- **UVs.** Allow overlap within solid swatches. Unwrap lettering and fly stitching separately. If a line looks wrong, compare the untextured mesh with the unlit base color.
- **Motion.** Resolve visible defects at rest first. Test for clipping in motion, then retest fixes in the reported pose and view. Never hide parts or change the source rig to mask defects.
- **Delivery.** Reopen the Blender file and reimport the FBX. Verify appearance, rig, and deformation. List untested cases.

## Apply only where relevant

| Feature | Construction and checks |
| --- | --- |
| Outfit changes | Reuse the original face, hands, halo, rig, and valid weights where permitted. |
| Base body meshes | Retain anatomical contours and joint loops. Remove pockets, fabric folds, and other clothing details. |
| Openings and layers | Trace the reference from sleeve to wrist, waist to skirt, and ankle to shoe. Reproduce the selected design's visible rim, inner return, band, overlap, or clear opening. Do not default to a plain tube or a generic cuff. Check the covered side and normals from below with backface culling. |
| Folds | Compare the closest game part in clay and unlit color. Decide whether each line comes from geometry, paint, a material boundary, or lighting. Follow the design-supported plane changes and let smooth areas remain smooth. Do not add, remove, or deepen a fold to meet a count. |
| Face and eyes | Check the face without fringe, then with it in place. Compare brows, eyelid slope, iris exposure, cheek and jaw against the design. Use the game sample for the eye bed, layer depth and edge flow. Check both eyes in profile and three-quarter views, including the mostly covered side. |
| Head and hair | Trace the jaw to the neck and the ear to the nape. Check layers in profile. Follow each lock and braid back to the main mass or a supporting bun or tie. |
| Jackets | Study a game jacket with a similar cut. Hide the hair and trace the lapels to the back collar. Compare shoulder and armhole cross sections and weights. Measure layer clearance where layers overlap. Check the shape against a comparable game sleeve or coat. Adjust ease locally. Avoid uniform scaling. Raise the arms and check for clipping between the shirt, lining, and shell. |
| Buttons and straps | Seat buttons against the fabric. Follow each strap from its anchor through the buckle to the folded end. |
| Movable props | Assign control bones and weights. Move, rotate, and reset each prop. Check for stray influences. |
| Removable parts | Keep editable parts separate. Preserve independent visibility switches on the merged game mesh. Check hair under hats and shirts under jackets. Remove straps and hardware with their bag. |

## Project targets

Set triangle counts, bone counts, texture sizes, and layer spacing from the current design and comparable measured references. Treat estimates as adjustable review ranges, not ceilings that override the design or sampled construction. Keep the details that make a part read and work. Recheck a local section when the shape still looks wrong even if its count is within range.

## Shader-aware export constraints

When a game render is requested, preserve the active render UV, material-slot boundaries, uniform object scale, renderer axes, root bind, vertex alpha, and any verified OL correspondence. A texture channel is part of the material contract. Do not move mask data into a normal or roughness map, premultiply packed alpha, or merge transparent and opaque slots only to simplify the mesh. Use the [BA Game material rendering](game-shader.md) channel matrix and run the UV probe after painting.
