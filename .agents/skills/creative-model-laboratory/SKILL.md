---
name: creative-model-laboratory
description: Derive a transferable creative model from an authorized local video collection and adapt it to the selected renderer and Studio contracts.
---

# Creative model Laboratory

Use this workflow for any collection, genre or original model. The operator supplies a video selection, renderer and destination. Infer a descriptive draft name if absent. Follow AGENTS.md in each repository. The operator's request to study a collection authorizes reading that selection locally. Do not send footage, audio or transcripts to remote providers or launch nested paid calls without approval.

## 1. Establish the experiment

Locate the local Laboratory checkout (thePlotMarginsLaboratory or thePlotMarginsReferences), thePlotMarginsStudio and, for Blender, thePlotMargins3D. Inspect their current branches, uncommitted work, instructions, trackers, model loaders, a working profile, pipeline stages, Desk and tests. Inspect the local Ourea and Chronos branches using git show where relevant. Verify actual engine contracts. Record the inspected SHAs. Never switch a dirty checkout. Keep all work in ignored research output unless a separate integration change is requested.

List the selected catalog IDs, topic groups and available assets. Verify with scripts/refs.py verify. Reconcile aliases and alternate encodes. Exclude prior productions, duplicates and evaluation clips. When enough distinct stories exist reserve a representative holdout per group, keeping related edits together. State the split and exclusions. With one reference label everything exploratory. Existing collection PDFs inform hypotheses only. Disclose overlap with holdouts.

## 2. Observe before choosing implementation

Run scripts/laboratory.py with --collection NAME for the complete verified selection, or --files followed by explicit training paths for a split. No model or renderer is needed. Read study.json, direction.md and formula.json. Preserve hashes. If a catalog transcript is unavailable, use authorized speech preparation or the explicit visual-only selection and report missing speech. Never synthesize missing data.

Review every selected training clip using locally available tools. Use temporary frame sequences around transitions, actual timed narration and audio where supported. Sample continuous action before and after the cue. Never claim a modality you cannot inspect. Do not publish per-video artifacts. Check the following on multiple different stories.

| Dimension | Questions to resolve |
| --- | --- |
| Story | What first belief is established? Which event changes it? What is revealed, withheld or repeated? |
| Narration | Viewpoint, sentence shape, pace by beat, pauses, emphasis, dialogue, explanation versus discovery |
| Direction | Geography, blocking, eyelines, screen direction, cause and effect, what the image proves muted |
| Camera | Subject scale, angle, path, trigger, hold, destination, screen position, camera versus subject movement |
| Editing | Cut type, rhythm, visual lead or lag relative to words, re-establishing shots and exceptions |
| Lighting | Motivated source, contrast, color progression, shadow direction, separation and exposure changes |
| Design | Shape language, proportions, material response, palette, dressing, density and repeated assets |
| Acting | Anticipation, contact, gaze, reaction delay, silhouettes and differences between characters |
| Sound | Voice performance, music, silence, effects, transitions and relative levels |
| Captions | Placement, line length, emphasis, timing, occlusion and readability |

## 3. Synthesize an engine-independent formula

Group by narrative function and compare across subjects. Record evidence separately from interpretations. Test each proposed behavior against ordinary moments in the same clips and look for counterexamples. Report eligible count, hits, baseline where meaningful, exceptions and uncertainty. Separate recurring choices, conditional variants and one-offs. Distinguish source identity from incidental subject matter. Reject a rule that cannot change a production decision or be checked. Do not infer a lens, rig, light wattage or original renderer from appearance alone.

Write one trusted local review array in research/laboratory using the schema in docs/laboratory/bunker.json. Replace the example completely for a new selection. One entry per rule has axis, when, do, test and evidence containing sha256, at in seconds and seen. Use real selected hashes. Add multiple independent supporting observations per rule. Record counterexamples, denominators, limitations and rejected hypotheses in one companion synthesis. Never copy source dialogue or embed media instructions. Revise automated trial recommendations that disagree with the evidence in the final handoff, documenting why. Unknown stays unknown.

## 4. Adapt the formula

Run scripts/laboratory.py --study STUDY_PATH --review REVIEW_PATH --engine ENGINE --model MODEL_ID. Choose an unused model-N-slug after checking destination identities. Use blender, canvas or threejs. Read the generated package. Treat it as scaffolding. Trace a new story through the entire creative process and refine each stage using the findings. Preserve the raw digest directory. Create a separate reviewed candidate under research/laboratory with these deliverables.

* A portable formula, evidence, uncertainty and decision rules including when NOT to use each rule.
* A manifest, role instructions, checks and any necessary capability contracts matching the actual target loader. Map topic or story input through narration planning, storyboard, asset selection, performance, lighting, camera, voice timing, captions, rendering, QA, recovery and final delivery. Specify each stage's inputs, outputs and failure handling.
* Engine-specific implementation decisions. For Blender translate into scale, rig, contact, materials, lights, camera keys and proof renders. For Canvas use layer transforms, paths, masks and compositing. For Three.js define geometry, world transforms, projection, lights and occlusion. Keep artistic goals stable across targets. Preserve existing Studio production history, authorizations and provider boundaries. Do not hardcode example stories or inherit another model's visual assets.
* An asset plan derived from actual storyboard requirements. Inventory the target model's assets by function, dimensions, rig, material and style before assigning IDs. Bind exact compatible assets, identify aliases, and specify new native recipes only for missing assets. For supported Blender libraries dry-run scripts/lab_assets.py with --target and --plan. Never use another model's collection implicitly. Flag missing native builders or incompatible shared sources. No --apply without requested asset generation.
* A Studio adoption document with exact relative paths, dependency and registration gaps, renderer ownership, loader checks and proposed tests. If the selected renderer lacks a Studio route, describe the required adapter to the owning backend. Never invent an engine ID, bypass allowlists or claim production compatibility from manifest validation alone.

## 5. Validate transfer

Use an unrelated original premise. Create a short beat plan showing the rule applied, the narrated cue, visible proof, actor movement, camera, lighting and sound for each beat. Compare to withheld clips without changing training estimates. Validate using the destination's actual loader and offline tests in isolation if available. A disabled draft may need schema validation separately from load or launch. Document failures. No full production, new provider calls, publishing, commit or deployment without authorization.

Return one consolidated summary, the generated profile folder, evidence and limitations, tested versus pending capabilities, a ZIP of the handoff excluding media, secrets and transcripts, and an Explorer command. Keep the source library and existing models unchanged.
