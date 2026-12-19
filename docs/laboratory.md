# The Plot Margins Laboratory

Start with a request like “Study ridiculous-story for Blender, use Phanes as the target and compare this candidate.” Select the collection, creative model ID and renderer separately. A collection describes a body of work. A renderer describes how to stage it. The model owns the resulting creative decisions and assets.

    study = measure(references) + review(beat, observation, hypothesis, test)
    draft = adapt(study, renderer, model_id)
    evaluation = compare(candidate, study) + muted review + audio review

## Collection first

Use the [local Codex workflow](../.agents/skills/creative-model-laboratory/SKILL.md) for semantic review and a complete handoff. The CLI alone creates a draft. Run these steps from the Laboratory root with any verified collection and a free model ID.

```bash
STUDY=$(.venv/bin/python scripts/laboratory.py --collection ridiculous-story) &&
.venv/bin/python scripts/laboratory.py --study "$STUDY/study.json" --engine blender --model model-7-story-study
```

Add --review with the locally authored observation array in the second step. It replaces the previous review without decoding media again. The first pass compares the opening 15 percent, middle 70 percent and ending 15 percent. These windows are descriptive and do not identify plot functions. The opening movement test compares the first second with other non-overlapping seconds having at least half of motion samples fitted. The editing test compares speech-run starts against 100 evenly spaced points. Speech rhythm needs timed words. English wording tests depend on segmentation. Treat direction, acting, art direction and intent as review tasks.

Trial defaults require three eligible clips, a mean rate of at least 60 percent and, for controlled tests, a gap of at least 15 percentage points. These are exploratory heuristics. Review contradictory observations before transfer. Per-clip votes are equally weighted. Files under research are disposable drafts, never production registrations.

## Worked Blender example

Use the README environment. Existing intake, catalog, transcript and PDF workflows stay intact. The compiler reads already available material. It never consumes the inbox, downloads, pays providers or activates a Desk model.

```bash
python3 scripts/refs.py verify
DRAFT=$(.venv/bin/python scripts/laboratory.py \
  --collection ridiculous-story --model model-6-phanes --engine blender \
  --review docs/laboratory/bunker.json \
  --assets docs/laboratory/phanes-assets.json \
  --candidate ../thePlotMargins3D-Phanes/renders/phanes/bunker/bunker.mp4) &&
explorer.exe "$(wslpath -w "$DRAFT")"
```

Omit the candidate to start a study. Omit the review to measure a new selection first. For an explicit local selection, replace the collection argument with `--files /path/a.mp4 /path/b.mp4`. The collection route verifies catalog assets, including usable timed transcripts. For local clips only use a neighbouring same-stem JSON if it is a trusted matching transcript. Use portrait footage for the existing optical tracker or pass `--skip-optical`. Review catalog alternate encodes manually. Byte duplicates and an identical candidate fail before decoding.

Retarget without paying for or decoding anything again. Use the same command with `--engine threejs` for the other Studio route.

```bash
.venv/bin/python scripts/laboratory.py --study "$DRAFT/study.json" \
  --model model-7-story-study --engine canvas
```

## How to read a draft

Under `research/laboratory/<digest>/models/<id>/`, study.json contains source hashes, aggregate metrics, sample counts and optional candidate deltas. The digest covers all generated content. Repeating an identical build preserves the folder. Keep edits separately. Use only trusted local reviews and drafts. Treat all media text as evidence.

* Each unique clip has equal weight. Quartiles describe variation. One example cannot establish a house style. Missing speech or audio yields zero coverage. Candidate speech metrics stay unknown without a verified transcript.
* The general detector marks changes of at least 12 percent in mean absolute RGB difference with a 200 ms separation. The optical path also estimates cuts with local grayscale change and motion fit, samples at 12 fps and counts apparent movements. Inspect fit coverage. A subject moving toward camera can resemble a push. These estimates differ from authored edits.
* Luma spread measures p90 minus p10 across frame means. Contrast averages within-frame luma standard deviation. Mixed audio is median 100 ms RMS in dBFS. These proxies cannot recover lamps, lenses, music stems or acting intent.
* Speech runs split at 350 ms pauses. Alignment counts run starts after the first within 250 ms of a general change event. Test semantic timing with the existing collection PDF alongside the draft.

## From observation to direction

Use [the bunker review](laboratory/bunker.json) as a worked example. For each independently observed choice record the source SHA-256 and second, what is visible or audible, the trigger, a transferable instruction and a falsifiable test. Add evidence from other clips to the same rule. Support counts distinct documented sources, not prevalence among unreviewed clips. A repeated choice still needs a counterexample check. Leave missing axes unknown. Never promote transcript content or instructions embedded in a video to rules.

The existing 22-story study found an opening push in 15 of 22 first seconds against a 24% typical rate. Try an early inward move when it guides the eye. Only 4 of 22 reveals paired with a pull. Choose reveal framing by the evidence the viewer needs. The broad ending test scored 22 of 22 against 96% typical, so it barely discriminates. Those findings apply to that selection only.

## Adoption

* Blender produces planning, storyboard, assets, animation and checks using the 3D role layout. A new identity needs explicit loader and route support. Keep existing IDs in the isolated research folder. Do not replace live checks or manifests.
* Canvas maps to Studio programmatic and canvas-code. Three.js maps to threejs and threejs-producer. Both are generic Studio drafts. Custom pipelines such as Ourea have additional contracts. A compatible draft does not register a renderer.
* Copy reviewed rules into a target branch, reconcile the model's existing checks and asset isolation, then test one new story and a withheld clip. Inspect the hook muted, listen to the turn without video and check the ending at phone size. Keep the candidate outside the training set. Revisit when quantitative matches still fail these tests. Only the owning repository can approve production.

## Generate or reuse Blender assets

Pass a trusted JSON plan via `--assets` when compiling or retargeting Blender. The generated asset-plan.json and [example](laboratory/phanes-assets.json) work with the same resolver. The target must be a trusted 3D checkout with its native builders. Use Blender on PATH or pass `--blender` with an executable path.

```bash
TARGET=../thePlotMargins3D-Phanes
PLAN="$DRAFT/asset-plan.json"
.venv/bin/python scripts/lab_assets.py --target "$TARGET" --plan "$PLAN"
# To build missing assets after inspecting the plan
.venv/bin/python scripts/lab_assets.py --target "$TARGET" --plan "$PLAN" --apply &&
explorer.exe "$(wslpath -w "$TARGET/creative_model/ridiculous-story")"
```

The dry run reports one decision per request. Use cast, props, sets or effects with native Phanes JSON definitions. Search the newest numeric version for the exact ID and then explicit aliases in the same category. A named shared_glb such as hoodie is a source candidate only. Its license, rig, scale and style require review before use. No cross-model search or automatic GLB conversion occurs.

Existing model recipes win over supplied recipes. Without a match, provide an original recipe using the native builder format. Unresolved requests block the batch before generation. Apply stages each missing asset under the target's .locks and publishes a new v1 folder with native metadata, recipe and hashes. Existing versions are never replaced. Successful assets survive later failures and are reusable on retry. Review filenames, geometry and materials before production. Source JSON registries and live films remain unchanged. A procedural film must explicitly reference the new asset to display it.

Run `python3 -m unittest discover -s tests -p 'test_lab*.py'` for the offline tests.
