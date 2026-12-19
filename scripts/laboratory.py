"""Offline, collection-level creative model compiler. Never activates a route."""
import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path

import numpy as np
import analyze
import reflib
import workflow
import formula

ROOT = analyze.ROOT
AXES = formula.AXES
ENGINES = {
    "canvas": ("programmatic", "canvas-code",
               "Separate foreground, action and background layers. Animate transforms and "
               "occlusion masks. Paint light pools and shadows on the receiving layers."),
    "threejs": ("threejs", "threejs-producer",
                "Block in world coordinates. Check camera projection and depth occlusion. "
                "Parent props to actors and test light response on moving geometry."),
    "blender": ("blender", "animation",
                "Block in metres with named collections and keyed contacts. Use practical "
                "lights and shadow receivers. Render a lit Eevee or Cycles proof with "
                "the delivery camera before committing the full sequence."),
}
TRANSLATION = {
    "blender": {
        "camera": "Key a camera rig and target independently. Check clipping at both ends.",
        "direction": "Block actor paths with floor marks in the master shot before coverage.",
        "design": "Use linked mesh instances with material and silhouette variants.",
        "lighting": "Key practical emission and matching area lights together. Inspect faces.",
        "acting": "Key gaze, head and torso separately. Pin planted feet through the turn.",
    },
    "canvas": {
        "camera": "Animate the view transform around the clue with depth-scaled parallax.",
        "direction": "Plot screen paths and layer crossings before adding close-ups.",
        "design": "Build reusable silhouettes and separate foreground cutouts.",
        "lighting": "Animate clipped tint layers and contact ellipses with the light source.",
        "acting": "Offset eye, face and body keys on separate pivots. Lock the foot pivot.",
    },
    "threejs": {
        "camera": "Drive a perspective camera and project the focal point to check framing.",
        "direction": "Block object paths in a shared scene and verify occlusion in depth.",
        "design": "Instance repeated geometry with material variation and separate hero meshes.",
        "lighting": "Pair emissive materials with scene lights and test shadow map bounds.",
        "acting": "Stagger Object3D joint rotations and verify world-space planted contacts.",
    },
}


def measure(path, speech, optical=True, observations=None):
    video, audio, duration, times, data, cuts, hist, levels, _ = analyze.measure(path, 12)
    words = [w for w in speech.get("words", []) if w["text"].strip()]
    runs = analyze.group_beats(words, .35)
    if any(end > duration + .5 for _, end, _ in runs):
        raise ValueError("Transcript exceeds video duration")
    result = {
        "seconds": duration,
        "change_events_per_min": len(cuts) * 60 / duration,
        "median_interval_s": np.median(np.diff([0, *cuts, duration])),
        "mean_frame_change_pct": data[0].mean(),
        "mean_luma_pct": data[1].mean(),
        "luma_p90_minus_p10_pp": np.ptp(np.percentile(data[1], [10, 90])),
        "contrast_pct": data[2].mean(),
        "saturation_pct": data[3].mean(),
        "mix_median_dbfs": np.median(levels) if len(levels) else None,
        "words_per_min": len(words) * 60 / duration if words else None,
        "median_words_per_run": np.median([n for _, _, n in runs]) if runs else None,
        "cuts_near_run_starts_pct": (
            100 * np.mean([any(abs(c - t) <= .25 for c in cuts) for t, _, _ in runs[1:]])
            if len(runs) > 1 else None),
    }
    scan = None
    if optical:
        import camera
        scan = camera.scan(path, trace=True)
        result["estimated_cuts_per_min"] = len(scan["cuts"]) * 60 / duration
        result["motion_fit_pct"] = 100 * scan["coverage"]
        for label, count in zip(camera.LABELS, scan["camera"]):
            result[label.lower().replace(" ", "_") + "_per_min"] = (
                count * 60 / duration if scan["coverage"] else None)
    if observations is not None:
        observations.append(formula.windows(times, data, levels, duration, cuts, speech, runs, scan))
    return {k: round(float(v), 4) if v is not None else None for k, v in result.items()}


def summarize(rows, candidate=None):
    result = {}
    for key in rows[0]:
        values = [r[key] for r in rows if r[key] is not None]
        item = {"n": len(values)}
        if values:
            q = np.percentile(values, [25, 50, 75])
            item.update(zip(("p25", "median", "p75"), map(float, q)))
        if candidate is not None:
            value = candidate[key]
            item["candidate"] = value
            if values and value is not None:
                item["delta_from_median"] = round(value - item["median"], 4)
        result[key] = item
    return result


def review(rules, durations):
    """Only curator-authored interpretations enter role text. Bind evidence to source bytes."""
    result = []
    for rule in rules:
        if rule["axis"] not in AXES or not all(
                isinstance(rule[k], str) and rule[k].strip() for k in ("when", "do", "test")):
            raise ValueError("Incomplete review rule")
        sources = set()
        for e in rule["evidence"]:
            sha = e["sha256"]
            if sha not in durations or not 0 <= e["at"] < durations[sha] or not e["seen"].strip():
                raise ValueError("Unbound or invalid observation")
            sources.add(sha)
        if not sources:
            raise ValueError("Rule needs source evidence")
        result.append({**rule, "support": len(sources), "selected": len(durations),
                       "status": "hypothesis" if len(sources) == 1 else "repeated observation"})
    return result


def validate_id(model):
    if not re.fullmatch(r"model-[1-9][0-9]*-[a-z0-9]+(?:-[a-z0-9]+)*", model) or len(model) > 100:
        raise ValueError("Expected model-N-slug")


def package(model, engine, study, assets=None):
    validate_id(model)
    route, producer, direction = ENGINES[engine]
    name = model.split("-", 2)[2].replace("-", " ").title()
    roles = {"planner": "planning.md", producer: producer + ".md"}
    if engine == "blender":
        roles.update(storyboard="storyboard.md", assets="assets.md")
    manifest = dict(schema_version=1, id=model, name=name, version="0.1.0",
                    enabled=False, production_validated=False, supported_engines=[route],
                    instructions=roles, description="Laboratory draft. Validate on an unseen story.")
    if engine == "blender":
        modes = ["reference", "topic", "exact_story"] if model == "model-6-phanes" else ["topic"]
        manifest.update(pipeline="blender", input_modes=modes, checks="checks.json")
    result = study.get("formula") or formula.derive([], study["rules"])
    tests = [r["test"] for group in result["decisions"].values() for r in group]
    files = {"manifest.json": manifest, "study.json": study,
             "checks.json": {"model_id": model, "review": tests,
                             "unobserved": sorted(set(AXES) - {r["axis"] for r in study["rules"]})}}
    files["formula.json"] = result
    files["direction.md"] = formula.render(result)
    if assets is not None:
        if engine != "blender" or (model == "model-6-phanes" and assets["library"] != "ridiculous-story"):
            raise ValueError("Asset plan does not match the Blender profile")
        files["asset-plan.json"] = assets
    evidence = ["Observed quartiles across clips (p25 / median / p75). Use as guides only."]
    for metric, suggestion in (
        ("words_per_min", "Read the rewritten script aloud near {v} words/min before timing shots."),
        ("median_words_per_run", "Try {v} words between pauses of at least 350 ms."),
        ("estimated_cuts_per_min", "Storyboard roughly {v} cuts/min, preserving motivated holds."),
        ("luma_p90_minus_p10_pp", "Test a bright and dark shot spanning about {v} luma points."),
        ("zoom_in_per_min", "Audit inward motion against {v} detected events/min. "
                            "Verify whether the subject or camera moved."),
    ):
        item = study["metrics"].get(metric)
        if item and item["n"]:
            evidence.append(suggestion.format(v=round(item["median"], 1)))
    for metric, item in study["metrics"].items():
        if item["n"]:
            evidence.append(f"- {metric} ({item['n']} clips) " +
                            " / ".join(f"{item[k]:.2f}" for k in ("p25", "median", "p75")))
    briefs = {
        "planner": "Write original narration. For each beat specify the belief before and "
                   "after, the spoken cue and a visible action that changes the belief.",
        "storyboard": "Map each cue to framing, subject, movement, contact and exit state. "
                      "Test whether the reversal reads muted.",
        "assets": "Inventory reusable model-owned assets first. Specify scale, pivots, "
                  "material response and expression variants required by the beats.",
        producer: direction + " Use only this model's assets. Check silhouettes and "
                  "contacts at delivery size and align action to final voice timings.",
    }
    for role, filename in roles.items():
        lines = [f"# {name} | {role}", briefs[role], *evidence]
        if role == "assets":
            lines.append("Use scripts/lab_assets.py in the Laboratory with the target checkout. "
                         "Resolve existing IDs and aliases before writing new recipes. "
                         "Inspect shared GLB compatibility before binding. Never rebuild a match.")
            if assets is not None:
                lines.append("Resolve asset-plan.json for " + assets["library"] + " first.")
        relevant = {
            "planner": ("story", "narration", "direction", "editing", "sound"),
            "storyboard": ("direction", "camera", "acting", "lighting", "editing", "captions"),
            "assets": ("design", "acting", "lighting"),
        }.get(role, AXES)
        lines.append(formula.render(result, relevant))
        if role == producer:
            for axis, instruction in TRANSLATION[engine].items():
                if result["decisions"][axis]:
                    lines.append(instruction)
        if role in ("storyboard", producer):
            for phase, values in result["phases"].items():
                if values:
                    lines.append(phase.title() + " reference medians " + ", ".join(
                        f"{k} {v['median']}" for k, v in values.items()))
        files[filename] = "\n\n".join(lines) + "\n"
    return files


def recompile(path, model, engine, assets=None, rules=None):
    """Retarget an existing local study without decoding the media again."""
    study = json.loads(path.read_text(encoding="utf-8"))
    if study["schema_version"] != 1 or not study["sources"]:
        raise ValueError("Unsupported study")
    if rules is not None:
        if any("seconds" not in s for s in study["sources"]) or "formula" not in study:
            raise ValueError("Re-measure this older study before revising evidence")
        study["rules"] = review(rules, {s["sha256"]: s["seconds"] for s in study["sources"]})
        result = study["formula"]
        revised = formula.derive([], study["rules"])
        for axis in AXES:
            measured = [r for r in result["decisions"][axis] if "signal" in r]
            result["decisions"][axis] = measured + revised["decisions"][axis]
        result["review_needed"] = revised["review_needed"]
    return package(model, engine, study, assets)


def build(model, engine, paths, rules=(), candidate=None, optical=True, collection=None, assets=None):
    validate_id(model)
    return package(model, engine, research(paths, rules, candidate, optical, collection), assets)


def research(paths, rules=(), candidate=None, optical=True, collection=None):
    observations = []
    sources = {}
    for path in paths:
        path = path.resolve(strict=True)
        sha = reflib.sha256_file(path)
        if sha in sources:
            raise ValueError(f"Duplicate source {sha}")
        sources[sha] = path
    if not sources:
        raise ValueError("Empty selection")
    holdout = reflib.sha256_file(candidate) if candidate else None
    if holdout in sources:
        raise ValueError("Candidate overlaps training selection")
    rows, provenance = {}, []
    for sha, path in sorted(sources.items()):
        speech = analyze.transcript(path)
        rows[sha] = measure(path, speech, optical, observations)
        provenance.append({"sha256": sha, "bytes": path.stat().st_size, "seconds": rows[sha]["seconds"],
                           "speech_sha256": digest(speech) if speech else None})
    checked = review(rules, {k: v["seconds"] for k, v in rows.items()})
    comparison = measure(candidate.resolve(), {}, optical) if candidate else None
    study = dict(schema_version=1, collection=collection, sources=provenance,
                 candidate_sha256=holdout, optical=optical,
                 metrics=summarize(list(rows.values()), comparison), rules=checked)
    study["formula"] = formula.derive(observations, checked)
    return study


def encode(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, indent=2) + "\n"


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def publish(files, root=ROOT):
    dest = root / "research" / "laboratory" / digest(files)
    if "manifest.json" in files:
        model = files["manifest.json"]["id"]
        validate_id(model)
        dest = dest / "models" / model
    with reflib.Lock(root, "laboratory"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp) / "draft"
            stage.mkdir()
            for filename, value in files.items():
                (stage / filename).write_bytes((value if isinstance(value, str)
                                                 else encode(value)).encode())
            if dest.exists():
                if ({p.name for p in dest.iterdir()} != set(files) or
                        any((dest / p.name).read_bytes() != p.read_bytes() for p in stage.iterdir())):
                    raise ValueError("Existing draft has local edits")
            else:
                stage.rename(dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--collection")
    source.add_argument("--study", type=Path)
    source.add_argument("--files", nargs="+", type=Path)
    parser.add_argument("--engine", choices=ENGINES)
    parser.add_argument("--model")
    parser.add_argument("--review", type=Path)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--skip-optical", action="store_true")
    args = parser.parse_args()
    if bool(args.engine) != bool(args.model) or (not args.engine and (args.study or args.assets)):
        parser.error("Supply both --engine and --model for adaptation, or neither for research")
    assets = json.loads(args.assets.read_text(encoding="utf-8")) if args.assets else None
    rules = json.loads(args.review.read_text(encoding="utf-8")) if args.review else None
    if args.study:
        if args.candidate or args.skip_optical:
            parser.error("Retargeting preserves measurements")
        print(publish(recompile(args.study, args.model, args.engine, assets, rules)))
        return
    paths = workflow.collection_files(ROOT, args.collection) if args.collection else args.files
    study = research(paths, rules or [], args.candidate, not args.skip_optical, args.collection)
    files = {"study.json": study, "formula.json": study["formula"],
             "direction.md": formula.render(study["formula"])}
    if args.engine:
        files = package(args.model, args.engine, study, assets)
    print(publish(files))


if __name__ == "__main__":
    main()
