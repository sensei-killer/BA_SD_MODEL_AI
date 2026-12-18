# BA SD Model AI

A production guide and local preparation tools for AI agents building super-deformed (SD) characters in the style of Blue Archive.

**Give the agent a design. Review one plan. Get an editable, tested character.** The agent owns the work in between, including finding references, preparing turnarounds, and fixing export problems.

## Start a project

Have your agent clone this repository into its workspace. Point it at the design and any folders it may use. The files can stay where they are. No skill installation, naming scheme, or hand-built reference sheet is required.

> Read AGENTS.md and follow the production guide. Make a new outfit for the character in my design. Use the references in my project folder. Preserve the face and proportions. Prepare the references yourself, bring me one plan, and wait for approval. Once I approve, finish and verify the model without asking me to review each step.

For an original character, replace the outfit instruction with a description of the new character. Mention a target rig, engine, or budget only if it matters. A design alone is enough to **start**. Exact compatibility with a particular asset requires evidence from that asset.

Already have a model or just want the style? Skip extraction. When a specific base is missing, the agent can [find and extract a local reference](docs/tools.md#optional-character-lookup) with one command using an existing bundle index. No database, background service, or recurring scan is required.

Local lookup accepts Chinese, English, Japanese, and Korean names from a private table. The [default export](docs/tools.md#character-export) saves a packed Blender file and a rigged FBX with the selected outfit, halo, carried items, equipment, and accessories. Render clean turnarounds directly from the same Blender file. Outlines, effects, and scene assets are available only with the optional [full source export](docs/tools.md#full-source-export).

For a request covering every local version of a character, the agent can [export separate models and turnarounds](docs/tools.md#multiple-versions) in one pass. Each model has a check report. Original textures stay available alongside any static display maps.

## What the agent does

| Before approval | After approval |
| --- | --- |
| Inspect available files and identify the character and relevant examples. | Build the mesh, UVs, textures, materials, skeleton, and skin weights. |
| Render the base, prepare matched flat-color and shaded views, and evaluate optional 3D drafts. | Compare against references, test deformations, fix defects, and recheck affected outputs. |
| Present one plan with the images, tradeoffs, measurable targets, and any costs. | Deliver a working Blender file, FBX, textures, review images, and a verification report. |

The person commissioning the model should not have to open Blender, split images, operate generation sites, or organize the project for the agent. External services are optional. A local workflow must remain available.

## Agent reference

1. [Agent instructions](AGENTS.md) define the approval boundary and how to work independently.
2. [Modeling rules](docs/modeling.md) explain how to study a comparable game mesh, adapt its construction, and test the parts in the design.
3. [Production guide](docs/production.md) covers reference selection, cameras, image generation, and delivery.
4. [Plan template](templates/plan.md) records the choices the user reviews once.
5. [Acceptance checks](docs/acceptance.md) specify what counts as a finished asset.
6. [Local tools](docs/tools.md) cover optional character lookup, inventory, and turnarounds.
7. [BA Game material rendering](docs/game-shader.md) documents the Agent render mode, channel matrix, authored tables, and map checks.
8. The [turnaround skill](.agents/skills/ba-sd-turnarounds/SKILL.md) lives in this checkout. Agents can read it directly before image generation.

## Model review

Run the [model audit](docs/model-audit.md) on an authorized example and on the working mesh. Compare the design overlay, unlit color, clay, triangulation and sections with one scale. Check local joins, seam weights and specified poses. The agent reviews what the numbers cannot establish, including facial likeness, how cloth hangs and where hair separates.

## Implementation status

The local tools inventory files, measure Blender and FBX references, render matched flat and shaded views in Blender, check their silhouettes, and assemble or split 16:9 sheets.

The [proportion tools](docs/tools.md#proportion-guides) turn a measured game reference into a clean pose sheet and a separate review overlay. Compare both generated sheets with the original scale. Matching outlines alone can miss a small head or misplaced eyes.

The [default shaded preview](docs/tools.md#material-settings) has the finish of a painted figure. Soft highlights follow the hair, matte cloth retains its folds, and nearby parts cast short contact shadows. Keep the flat version for color sampling. Use the shaded version to judge form.

**Use two images for every [shaded turnaround](docs/production.md#example-material-instruction), including the first attempt and every retry.** The checked flat-color master goes first and controls the design and framing. A single sheet of material close-ups goes second and guides the surface finish.

The optional [Gemini web tool](scripts/gemini/README.md) uses an approved, signed-in Chrome session to generate one sheet at a time. A local manifest makes the source of each edit explicit. The tool checks the selected account, input files, and request receipt before sending.

The agent selects the outfit, checks facial details and materials, and builds the final asset. Hosted 3D generation remains separate.

This is an independent project. Examples and targets come from the supplied references. No game assets or official production specifications are included. See [LICENSE](LICENSE) for the repository license.
