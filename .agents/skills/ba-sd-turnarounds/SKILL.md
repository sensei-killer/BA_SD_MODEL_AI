---
name: ba-sd-turnarounds
description: Prepare or review Blue Archive style SD character model sheets. Use before generating a flat turnaround, adding MatCap shading, or sending front, anatomical left, and back images to a 3D service. Also use when a generated character looks too tall, thin, wide, or small-headed.
---

# Measure first

Choose one permitted game model in a neutral pose as the primary scale reference. For a new outfit, use the same character. For an original, match the intended build, height and stance. Use a shared body to check fit. If there is no suitable game model, use a measured body or drawing and label the scale provisional. Never carry another job's proportions forward by default.

1. Make a clean 16:9 orthographic sheet with equal front, anatomical left and back panels. Center the body axis, align soles, use one scale and reserve headroom for the design. Keep separate props off the sheet. Use the [local tools](../../../docs/tools.md#proportion-guides) when available.
2. Check the actual rig and the marked overlay. Measure from soles to the main crown, excluding bows, halos and raised hair. Confirm the eye line, chin, shoulder width, elbows, wrists, fingertip height and span, hips, knees, ankles and profile depth. Distinguish joint centers from loose cloth. Check footwear, pose and any intentional departures. Save the verified targets with the job.

# Generate and inspect

- **Flat first.** Give Image 1 authority over identity, clothing, colors and asymmetry. Give Image 2, the clean game sheet, authority over framing, pose and proportions. Preserve the approved face on outfit changes. For an original, explicitly exclude the reference character's features. Put the measured head ratio, eye line, chin and reach early in the [prompt](../../../docs/production.md#example-design-instruction). State which direction the measurements run and what counts toward height. Keep the scale sheet free of guides and labels. Use additional references only when needed.
- **Check before shading.** Overlay all three views on the same target grid. Compare ground and crown first. Separate changes in framing from changes in body ratios, internal landmarks and limb widths. Inspect side direction and asymmetry. Record hidden points as unverified. For local drift, edit just the affected regions in all views. For a repeated proportion error, correct the flat master before another generation. Never resize individual panels to hide drift.
- **[Shade in place](../../../docs/production.md#example-material-instruction).** Keep the checked flat sheet as the only layout guide. Specify rounded volumes, edge thickness and contact shadows that read at thumbnail size. If needed, add close-ups of the desired finish without a second full figure. Check margins, gutters, internal landmarks and silhouettes against both the master and the targets. Keep the flat master for painting.
- **Decide on 3D.** Split only checked material views. Retain useful parts of existing drafts when the remaining fixes are practical in modeling. Retry only when better inputs can resolve a missing view or shape. Record any residual drift and which measurements take priority.

These are internal checks. Keep source files intact and project materials private. Prepare locally when the user runs the services. Upload or spend only with authorization.
