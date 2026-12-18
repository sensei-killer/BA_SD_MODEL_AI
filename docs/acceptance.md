# Acceptance checks

The agent runs these checks, fixes failures, and repeats affected tests. Use the limits in the approved plan. Record actual measurements alongside targets. In the absence of a target, report the observation and its effect instead of inventing a passing threshold.

## Evidence to keep

| Area | Check | Evidence |
| --- | --- | --- |
| Identity | Compare the approved face, head-to-body ratio, and protected features in the same pose and projection. | Front and side overlays, close-up, measured landmark differences |
| Proportions | Compare both sheets and the reimported rest pose with the same game targets. Separate framing changes from changes in head size, reach and leg thickness. | [Scale overlays](tools.md#proportion-guides), measured differences and unverified landmarks |
| Design | Check silhouette, colors, front-to-back continuity, accessory counts, and left/right placement. | Flat and shaded three-view sheets, plus a three-quarter render |
| Material reference | Check hair separation, soft facial transitions, fabric volume, and contact shadows. Verify that printed details remain flat and that shading has not changed the silhouette. | Matched close-ups of the hair, mouth, and layered clothing |
| Geometry | Measure final triangulated counts by part. Inspect open boundaries, unintended internal faces, normals, intersections, loose geometry, and joint loops. | Counts and wireframe views, including any intentional open shells |
| Clothing | Compare [openings and layers](modeling.md#apply-only-where-relevant) with the reference mesh. Check seams, lining, and clearance in motion. Distinguish intended overlaps from visible clipping. | Reference and build cross sections, plus matching pose views |
| Removable items | Toggle items in Blender and in any reimported multipart FBX. For merged exports, import each supported FBX variant. Check exposed surfaces and strap fit in motion. Moving a hidden prop must leave the remaining mesh unchanged. | Each supported combination, its switches or file, and the reset result |
| UVs | Check for missing UVs, unintended overlaps, and mirrored lettering or seams. Allow shared solid swatches. Check stretch, texel density, and padding at target resolution. | UV overlay, checker render, and shared regions |
| Textures | Reopen without source folders. Check image links, color treatment, masks, alpha edges, and painted detail at gameplay size. | Material list, atlas sizes, close-up and small preview |
| Game material render | If requested, check the native game copy independently from the clean FBX export. Verify shader rows, channel color spaces, UV transforms, alpha mode, lighting preset, and outline correspondence. | shader-inputs.json, shader-geometry.json, views/game/study.json, three orthographic game views, perspective view |
| Rig | Compare bone names, hierarchy, rest pose, scale, and binding against the plan. Find unweighted vertices, stray assignments, unnormalized weights, and excess influences. | Skeleton comparison, counts, and worst affected regions |
| Deformation | Inspect shoulders raised, elbows and knees bent, hips flexed, head turned, and supported expressions. Check hair, sleeves, skirt, and attached parts for collapse or clipping. | Front, side, and three-quarter pose renders |
| Export | Open the saved Blender file and import the FBX in a separate clean scene. Compare transforms, orientation, scale, geometry, UVs, materials, rig, and poses. Run target-engine checks if required. | Import log, comparison images, and named software versions |

For reported defects, reproduce the outfit, camera, and pose. Compare before and after, then test nearby poses and reset. State which combinations and motions were tested.

Read [model audit coverage](model-audit.md#read-the-results) before assigning a result. A mesh can have normalized weights while the hand misses its cuff. A matching head ratio can hide a misplaced eye. Treat missing landmarks, unresolved joins, unreviewed images and motion without a measurable response as open items. Compare each finding with the design and the construction of the reference. Recheck the same region after corrections.

Use **pass**, **fail**, **untested**, or **not applicable** for each result. Explain every exception. A clean Blender import does not establish engine compatibility. A successful export command alone does not establish that the exported asset works.

## Delivery package

```text
delivery/
  character.blend
  character.fbx
  textures/
  previews/
    flat.png
    shaded.png
    wireframe.png
    poses.png
  report.md
```

Include any additional approved formats and dependencies. Use portable paths. Keep draft meshes, source references, hidden construction objects, and unrelated scene data out of the package.

In `report.md`, identify the approved plan, tool versions, each check's target and actual result, evidence paths, fixes, and remaining limitations. Verify the package from a fresh location. If a required check fails or remains untested, mark the delivery incomplete and explain the specific blocker. Report a complete delivery only when every required check passes.
