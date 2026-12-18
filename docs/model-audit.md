# Model audit

Use `python scripts/prep.py audit` on a permitted game sample and the working mesh. Keep sources read-only and choose a new private output directory for each run. Blender reads the saved frame of a .blend or a clean static FBX import. Confirm the intended pose first. Blender supplies NumPy. The host uses the same Pillow dependency as [study](tools.md#study).

## Run a comparison

1. Inventory the two inputs. Read `study.json` for the selection and `audit.json` for material regions, component IDs, bounds, mesh counts and rig names.
2. Identify the source construction. Inspect the corresponding part and its neighbors. Write a private check file for each model using the [fictional template](../templates/model-audit.json). Replace its names, measurements and expectations. Omit irrelevant sections.
3. Use the same view names, angles and spans on both models. Align the center on the corresponding landmark without scaling. Supply the checked design and **project** targets separately. The game model guides construction. The design controls identity, costume and deliberate differences.
4. Open the plates, investigate discrepancies and record the resulting design decision. Repeat the affected checks on the revised mesh and the clean reimport.

```sh
python scripts/prep.py audit work/sample/base.blend work/sample/base-inventory --include "Body*"
python scripts/prep.py audit work/sample/build.blend work/sample/build-inventory
python scripts/prep.py audit work/sample/base.blend work/sample/reference --include "Body*" --checks work/sample/reference.json
python scripts/prep.py audit work/sample/build.blend work/sample/review --checks work/sample/build.json --reference work/sample/reference --targets work/sample/targets.json --sheet work/sample/design.png
```

Use `--blender` to specify an executable, `--front=-Y` to override orientation and repeated `--include` or `--exclude` patterns to isolate the outfit. As in study, the selection excludes hidden objects and defaults to the character group for exported libraries. Use `--include "*"` to include visible accessories. The source list can contain multiple costumes, hidden meshes and unused rigs. Use `selected` and `totals` for the measured subset.

## Identify parts and joins

Each entry in `parts` names an exact `object`. Optionally select an exact `material`, then a zero-based `component`, then a `box` of lower and upper world XYZ corners. A box selects whole polygons by center. Its cut creates artificial boundaries. Confirm that the selected region covers the entire connection. Component order follows decreasing evaluated triangle count and breaks ties by first polygon. Reconfirm IDs after any edits or reimport.

The report separates shared indices from matching world positions. It groups faces by complete edges and keeps the mesh unchanged. `epsilon` defaults to 0.000001 Blender units for positional comparisons. Set it for the actual scale and precision. This tolerance is independent of garment clearance, desired seam count and acceptable weight differences.

| Join expectation | Evidence and limits |
| --- | --- |
| `observe` (default) | Report geometry without declaring intent. Inspect open rims and possible supports before choosing another test. |
| `contact` | Minimum surface distance within epsilon. Crossings count. This cannot establish that the parts are welded or that the overlap is hidden. |
| `gap` | Minimum surface distance greater than epsilon. Use for intended surface separation. Check containment separately. |
| `seam` | At least one complete coincident edge. Optional `edges` specifies an exact count. Optional `max_weight_delta` compares deform weights by bone on matching endpoints of a common rig. Unknown weights remain unverified when a limit is requested. Check the extent and shape of the entire seam in the plate. |
| `anchor` | Test a single descending or projecting piece `a` against its actual support `b`. Supply the signed world `axis` toward its root and a local `depth`. Separate the cap from contact elsewhere on the strand. |

For an anchor, the cap consists of vertices within epsilon of the end along the chosen axis. The root region uses triangle centroids within the selected depth. The tool estimates containment by solid angle on a single closed, consistently wound support. A fully buried cap is consistent. An outside cap with a separated root region conflicts. Open supports, grazing or partial contacts require inspection. Check the anchor direction on angled or curved locks. For an intermediate support, check both connections through the bun, tie or ring. Never infer a loose root from a single distance to the scalp.

A typical seam request in `joins` might read `"collar": {"a":"shell","b":"neck","expect":"seam","edges":8,"max_weight_delta":0.00001}`. Take those limits from the current construction. A deliberately overlapped collar needs a different check.

## Measure proportions

Use `--targets` with the [turnaround targets](tools.md#proportion-guides). The optional `landmarks` map uses one part name or a list per feature. `sole` sets the floor. Use the main hair mass for the highest `crown`, the face shell for the lowest `chin`, the iris bounds for mid-height `eyes` and both hands for the lowest `fingertips` and horizontal span. For `joints` give exact left and right bone names in that order. Shoulder, elbow, wrist, hip, knee and ankle are supported. Without an explicit map the tool tries the compatible game-rig estimator.

The report preserves the signed difference in world units and the difference in proportions as percentage points of crown height. Check coverage and the original artwork before moving a feature. A recorded measurement can be off target. When the target and the checked master differ, keep both observations visible.

## Compare shape and material

Specify a world `center`, square orthographic `span`, `parts` and a `direction` from the mesh toward the camera. Use a signed axis or XYZ vector. Optional `up` defaults to +Z and must differ from the viewing axis. Set `cull` to true to hide backfaces in clay and wire views. With `framing` set to `full`, a silhouette touching the image border stops that run. The default `detail` allows a deliberate crop.

- `plate.png` aligns unlit preview, faceted clay, evaluated triangles and the section through the center. Each grid interval spans one tenth of the view. `section.json` keeps the projected segments in world units. Empty sections can mean the plane missed the region. Inspect a second angle.
- The unlit path uses the study preview material. For unsupported shaders the plate labels the missing evidence. Check the original material or [game render](game-shader.md) independently.
- With `--reference`, open `comparison.png` and `silhouette.png`. Green marks the candidate alone, orange the reference alone and slate the common area. Keep matching view names, axes, span, world-space center, sole origin, framing and culling. Independent recentering or rescaling hides proportion drift. Designed differences can dominate the pixel counts.
- With `--sheet` and `--targets`, use full views named `front`, `left` and `back` of the complete intended outfit. The aligned 16:9 sheet must use the same world origin, front and pose. `design-overlay.png` traces the candidate in teal at one scale, without individual fitting. Check side depth, garment width, facial exposure and any reported clipping.

## Probe a pose

After resolving visible rest issues, add a private `poses` object to test particular joins. For example, the following fragment sets one local XYZ rotation in radians. A local `location` in Blender units is also supported. Use actual control names and verified values from the rig.

```json
{
  "poses": {
    "bend": {
      "rigs": {"SampleRig": {"Forearm.L": {"rotation_euler": [0.35, 0, 0]}}},
      "joins": ["wrist"]
    }
  }
}
```

The probe follows the original polygons through the movement. It reports displacements and rechecks the requested contact, gap or seam. Anchor directions only apply to the saved frame. Topology changes invalidate correspondence. The helper restores the pose in memory and checks the selected vertices against their original positions. A control may be overridden by constraints. Inspect posed views separately for clipping, collapse and the intended angle. Plates show the saved frame only.

## Read the results

Open `review.md` for an editable evidence index. Read `coverage`, `measurements` and `warnings` in `audit.json`. A successful command means the report was created. For automation, add `--fail-on-conflict` to preserve the evidence and exit 2 on explicit join or pose conflicts. A matching join is consistent with its specific request only. Investigate conflicts, unknowns and poses without measurable response. Audit the unsupported or unmeasured parts manually. A report never grants acceptance.

Keep one short private record per issue. Name the reference, observed structure, project adaptation, evidence, result and next check. Follow [acceptance](acceptance.md) for the final decision. Verify the tool itself with `python tests/audit_smoke.py --blender blender` using synthetic data.
