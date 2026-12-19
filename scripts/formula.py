"""Engine-independent evidence and production decisions for a collection."""
import re
from statistics import median

import numpy as np
import patterns

AXES = ("story", "narration", "direction", "camera", "editing", "lighting",
        "design", "acting", "sound", "captions")
# Conditions are observable. Story intent needs a reviewed observation.
SIGNALS = {
    "opening_push": ("camera", "opening the scene", "try moving inward during the first second",
                     "Does the move land on the clue?", "other_push"),
    "opening_question": ("story", "writing the first sentence", "pose the central question",
                         "Is a question audible in the opening?", None),
    "brief_opening": ("narration", "introducing the premise", "try ten words or fewer",
                      "Does the first sentence fit in one spoken beat?", None),
    "brief_ending": ("narration", "closing the piece", "try a final sentence of eight words or fewer",
                     "Does the final phrase land without a second explanation?", None),
    "address": ("narration", "establishing viewpoint", "address the viewer directly",
                "Does the opening address the viewer?", None),
    "speech_cut": ("editing", "starting a new spoken run", "place a cut near the first word",
                   "Is the cut within a quarter second of the cue?", "other_cut"),
    "dark_exit": ("lighting", "closing the sequence", "let the ending fall darker than the opening",
                  "Does the ending read at least ten luma points darker?", None),
    "bright_exit": ("lighting", "closing the sequence", "let the ending brighten relative to the opening",
                    "Does the ending read at least ten luma points brighter?", None),
    "quiet_exit": ("sound", "ending the sequence", "leave space with a quieter closing mix",
                   "Is the final window at least six dB below the middle?", None),
}


def windows(times, data, levels, seconds, cuts, speech, runs, scan):
    """One vote per clip. Never persist frame, word or shot timelines."""
    phases, signals = {}, {}
    for name, a, b in (("opening", 0, .15), ("middle", .15, .85), ("ending", .85, 1)):
        mask = (times >= seconds * a) & (times < seconds * b)
        mix = levels[int(len(levels)*a):int(len(levels)*b)]
        if mask.any():
            phase = {key: float(np.mean(row[mask])) for key, row in zip(
                ("change_pct", "luma_pct", "contrast_pct", "saturation_pct"), data)}
            if len(mix):
                phase["mix_dbfs"] = float(np.median(mix))
            phases[name] = phase
    if "ending" in phases and seconds >= 3:
        delta = phases["ending"]["luma_pct"] - phases["opening"]["luma_pct"]
        signals.update(dark_exit=delta <= -10, bright_exit=delta >= 10)
        if all("mix_dbfs" in phases.get(p, {}) for p in ("middle", "ending")):
            signals["quiet_exit"] = phases["ending"]["mix_dbfs"] <= phases["middle"]["mix_dbfs"] - 6
    profile = patterns.profile(speech)
    if profile:
        flags, lengths = profile
        signals.update(brief_opening=flags[0], address=flags[1], brief_ending=flags[-1])
        if lengths:
            text = speech.get("text") or " ".join(w["text"] for w in speech["words"])
            signals["opening_question"] = re.split(r"(?<=[.!?])\s+", text.strip())[0].endswith("?")
    if scan is not None:
        import camera
        cuts = scan["cuts"]
        velocity = scan["velocity"]
        barrier = np.zeros(len(velocity), dtype=bool)
        for t in cuts:
            barrier[round(t * camera.FPS)] = True
        votes = []
        for i in range(0, len(velocity) - camera.FPS + 1, camera.FPS):
            chunk = velocity[i:i+camera.FPS]
            if np.isfinite(chunk[:, 2]).mean() >= .5:
                votes.append((i, int(camera.episodes(chunk, barrier[i:i+camera.FPS])[5] > 0)))
        if len(votes) >= 2 and votes[0][0] == 0:
            signals["opening_push"] = votes[0][1]
            signals["other_push"] = float(np.mean([v for _, v in votes[1:]]))
    if len(runs) >= 3:
        def rate(points):
            return float(np.mean([any(abs(t-c) <= .25 for c in cuts) for t in points]))
        signals["speech_cut"] = rate([r[0] for r in runs[1:]])
        signals["other_cut"] = rate(np.linspace(0, seconds, 100, endpoint=False))
    return phases, signals


def derive(observations, rules):
    phases, tests = {}, {}
    for phase in ("opening", "middle", "ending"):
        values = [p[phase] for p, _ in observations if phase in p]
        phases[phase] = {}
        for key in sorted({k for row in values for k in row}):
            sample = [row[key] for row in values if key in row]
            phases[phase][key] = {"median": round(median(sample), 3), "n": len(sample)}
    decisions = {key: [] for key in AXES}
    for name, (axis, when, action, test, control) in SIGNALS.items():
        rows = [s for _, s in observations if s.get(name) is not None
                and (not control or s.get(control) is not None)]
        n = len(rows)
        if not n:
            tests[name] = {"n": 0, "status": "unknown"}
            continue
        rate = sum(float(s[name]) for s in rows) / n
        baseline = sum(s[control] for s in rows) / n if control else None
        supported = n >= 3 and rate >= .60 and (baseline is None or rate - baseline >= .15)
        status = "trial" if supported else "insufficient" if n < 3 else "no default"
        tests[name] = {"n": n, "rate": round(rate, 4), "baseline": baseline, "status": status}
        if supported:
            decisions[axis].append(dict(when=when, do=action, test=test, signal=name, status=status))
    for rule in rules:
        decisions[rule["axis"]].append({k: rule[k] for k in ("when", "do", "test", "status", "support")})
    return dict(version=1, phases=phases, tests=tests, decisions=decisions,
                review_needed=[axis for axis in AXES if not any(r["axis"] == axis for r in rules)])


def render(formula, axes=AXES):
    lines = ["# Creative direction", "Trial rules are descriptive. Test them on an unseen story."]
    for axis in axes:
        lines.append("## " + axis.title())
        if not formula["decisions"][axis]:
            lines.append("Unknown. Review representative sequences before specifying this choice.")
        for rule in formula["decisions"][axis]:
            if "signal" in rule:
                evidence = formula["tests"][rule["signal"]]
                label = f"trial, {evidence['rate']:.0%} average across {evidence['n']} clips"
            else:
                label = f"{rule['status']}, {rule['support']} documented"
            lines.append(f"When {rule['when']}, {rule['do']} ({label}). {rule['test']}")
    return "\n\n".join(lines) + "\n"
