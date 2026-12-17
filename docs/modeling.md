# Blue Archive SD character modeling

## Core rules

- **Design.** Check silhouettes, accessory size, and left/right placement against the latest annotations and original front and back views. Treat generated images and meshes as secondary references.
- **Game references.** Inspect a comparable Blue Archive mesh first. Name the reference, explain how it solves the problem, and state what to adapt. Check another model when needed. Label any assumptions.
- **Proportions.** Use the [measured turnaround](../.agents/skills/ba-sd-turnarounds/SKILL.md) to check the head, body and limbs before generation and again on the resting rig after export.
- **Topology.** Compare edge flow, face area, and joint loops by region. Use geometry for silhouettes, connections, and deformation. Paint shallow folds and prints.
- **UVs.** Allow overlap within solid swatches. Unwrap lettering and fly stitching separately. If a line looks wrong, compare the untextured mesh with the unlit base color.
- **Motion.** Test for clipping in motion. Retest fixes in the reported pose and camera view. Never hide parts or change the source rig to mask defects.
- **Delivery.** Reopen the Blender file and reimport the FBX. Verify appearance, rig, and deformation. List untested cases.

## Apply only where relevant

| Feature | Construction and checks |
| --- | --- |
| Outfit changes | Reuse the original face, hands, halo, rig, and valid weights where permitted. |
| Base body meshes | Retain anatomical contours and joint loops. Remove pockets, fabric folds, and other clothing details. |
| Garment openings | Trace necklines, cuffs, hems, and pant legs on a similar game mesh. Use wireframes and cross sections to see where edges turn inward, close, or overlap the body. Adapt those finishes. Enable backface culling. Check gaps, seams, and normals from below, then raise the arms and bend the knees. |
| Jackets | Study a game jacket with a similar cut. Hide the hair and trace the lapels to the back collar. Compare shoulder and armhole cross sections and weights. Measure fold width and layer clearance separately. Adjust ease locally. Avoid uniform scaling. Raise the arms and check for clipping between the shirt, lining, and shell. |
| Buttons and straps | Seat buttons against the fabric. Follow each strap from its anchor through the buckle to the folded end. |
| Movable props | Assign control bones and weights. Move, rotate, and reset each prop. Check for stray influences. |
| Removable parts | Keep editable parts separate. Preserve independent visibility switches on the merged game mesh. Check hair under hats and shirts under jackets. Remove straps and hardware with their bag. |

## Project targets

Set triangle counts, bone counts, texture sizes, and layer spacing from the current design and measured references. Treat past values as examples.
