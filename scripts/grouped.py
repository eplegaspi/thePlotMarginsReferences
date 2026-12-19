"""A single comparative report, grouped first by subject and storytelling format."""

import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from analyze import ROOT, layout, TEAL, GRAY, INK, PALE, DARK, GOLD, PAPER, group_beats
from collection_report import histogram_palette, FAMILIES
import camera
import reflib

TOPICS = ["Mechanical", "History", "Nature", "Science"]
FORMATS = ["Explanatory", "Documentary"]


def measure(record, threshold, pause, cache=None):
    assets = {a["role"]: a for a in record["assets"]}
    path = ROOT / assets["video"]["path"]
    digest = assets["video"]["sha256"]
    if reflib.sha256_file(path) != digest:
        raise ValueError("Video integrity failure")
    file = cache / (digest + ".npz") if cache else None
    if file and file.exists() and threshold == 12:
        with np.load(file) as z:
            m = json.loads(str(z["metrics"]))
            m["hist"] = z["hist"]
    else:
        m = camera.scan(path, threshold)
    n = len(m["cuts"])
    spans = np.diff([0, *m["cuts"], m["duration"]])
    hist = m.pop("hist")
    palette = histogram_palette(
        hist / hist.sum(), int(hist.sum() // (camera.WIDTH * camera.HEIGHT))
    )
    m.update(
        record["research_group"],
        count=n,
        rate=60 * n / m["duration"],
        spans=spans,
        shares=palette["shares"],
        samples=palette["samples"],
    )
    if record.get("speech_status") == "unusable":
        return m
    source = ROOT / assets["transcript"]["path"]
    if reflib.sha256_file(source) != assets["transcript"]["sha256"]:
        raise ValueError("Transcript integrity failure")
    d = reflib.read_transcript(source)
    w = [a for a in d["words"] if a["text"].strip() and a["start"] < m["duration"]]
    if not w:
        return m
    phrases = group_beats(w, pause)
    s = d.get("text") or " ".join(a["text"] for a in w)
    sentences = re.split(r"(?<=[.!?])\s+", s.strip())
    lengths = [
        len(re.findall(r"\b\w+(?:['’]\w+)*\b", sentence)) for sentence in sentences
    ]
    mid = " ".join(sentences[1:-1])
    m.update(
        words=len(w),
        wpm=len(w) * 60 / m["duration"],
        phrases=len(phrases),
        sentences=lengths,
        gaps=[b[0] - a[1] for a, b in zip(phrases, phrases[1:])],
        near=sum(any(abs(g[0] - t) <= 0.30 for t in m["cuts"]) for g in phrases[1:]),
        cues=[
            bool(re.search(pattern, section, re.I))
            for pattern, section in [
                (r"\b(?:he|she|his|her|they|their)\b", sentences[0]),
                (r"\byou(?:r)?\b", sentences[0]),
                (r"\b(?:but|instead|yet|however)\b", mid),
                (r"\b(?:then|until|finally)\b", mid),
                (r"\b(?:because|meaning|which is why|you see)\b", s),
                (r"\?", s),
                (r"\byou see\b", s),
                (r"\b(?:subscribe|follow|hit like)\b", sentences[-1]),
            ]
        ],
    )
    return m


def summarize(rows):
    def avg(k):
        return np.mean([r[k] for r in rows], axis=0)

    voiced = [r for r in rows if "wpm" in r]
    camera_counts = avg("camera")
    spans = np.concatenate([r["spans"] for r in rows])
    result = dict(
        n=len(rows),
        duration=avg("duration"),
        count=avg("count"),
        rate=avg("rate"),
        shot=spans.mean(),
        brightness=avg("color")[0],
        sat=avg("color")[1],
        contrast=avg("color")[2],
        shares=avg("shares"),
        moves=camera_counts,
        pan=sum(camera_counts[:2]),
        tilt=sum(camera_counts[2:4]),
        out=camera_counts[4],
        zin=camera_counts[5],
        roll=camera_counts[6],
        coverage=100 * avg("coverage"),
        speech=len(voiced),
    )
    if voiced:
        for name in ["words", "wpm", "phrases", "cues"]:
            result[name] = np.mean([r[name] for r in voiced], axis=0)
        result["sentence"] = np.median([s for r in voiced for s in r["sentences"]])
        result["opening"] = np.median([r["sentences"][0] for r in voiced])
        result["ending"] = np.median([r["sentences"][-1] for r in voiced])
    return result


def generate(name, threshold=12, pause=0.35, cache=None):
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Invalid collection")
    lib = reflib.Library(ROOT)
    selected = [r for r in lib.by_id.values() if name in r.get("collections", [])]
    groups = {}
    for r in selected:
        info = r["research_group"]
        pair = info["classification"], info["format"]
        assert pair[0] in TOPICS and pair[1] in FORMATS
        groups.setdefault(pair, []).append(r)
    records = [r for pair in sorted(groups) for r in groups[pair]]
    if not records:
        raise ValueError("Empty study")
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(lambda r: measure(r, threshold, pause, cache), records))
    dest = ROOT / "research" / "collections" / name / "analysis.pdf"
    dest.parent.mkdir(exist_ok=True, parents=True)
    with reflib.Lock(ROOT, "grouped-report"), tempfile.TemporaryDirectory(
        dir=ROOT / ".locks"
    ) as tmp:
        pdf = Path(tmp) / "analysis.pdf"
        render(rows, pdf, threshold, pause)
        os.replace(pdf, dest)
    print(dest)


def render(rows, dest, threshold, pause):
    allstats = summarize(rows)
    n = len(rows)

    def subset(t=None, f=None):
        return [
            x
            for x in rows
            if (not t or x["classification"] == t) and (not f or x["format"] == f)
        ]

    def groups():
        yield "All videos", allstats
        for t in TOPICS:
            if subset(t):
                yield t, summarize(subset(t))
        for f in FORMATS:
            if subset(f=f):
                yield f, summarize(subset(f=f))
        for t in TOPICS:
            for f in FORMATS:
                if subset(t, f):
                    yield t + " / " + f[:3], summarize(subset(t, f))

    matrix = list(groups())
    pdf, page, text, rect, table = layout(
        dest, f"ZACK D. FILMS    /    {n} SHORTS    /    GROUPED STUDY", 10
    )

    def note(title, a, b):
        rect(42, 648, 528, 84, DARK, 4)
        text(55, 671, title, 9, GOLD, True)
        text(55, 694, a, 11, PAPER, width=496)
        text(55, 712, b, 10, PAPER, width=496)

    def heading(i, topic, title, line):
        page(title, f"{i:02d}  /  {topic}", "ZACK D. FILMS")
        text(42, 138, line, 11, GRAY)

    def grid(fields, labels, fmt=None, voiced=False):
        widths = [134, 34] + [360 / len(labels)] * len(labels)
        body = []
        for label, s in matrix:
            cells = [label, str(s["speech" if voiced else "n"])]
            for j, key in enumerate(fields):
                val = key(s) if callable(key) else s.get(key)
                cells.append(
                    "-" if val is None else format(val, fmt[j] if fmt else ".2f")
                )
            body.append(cells)
        table(163, ["GROUP", "N", *labels], body, widths, 26)
        text(
            42,
            604,
            "Exp = Explanatory.   Doc = Documentary.   Topic and format totals describe the same sample.",
            9,
            GRAY,
        )
        text(
            42,
            621,
            (
                "N is the number of usable narrations."
                if voiced
                else "N is the number of videos. Small groups can be strongly influenced by one unusual clip."
            ),
            9,
            GRAY,
        )

    def bars(y, items, scale, step=30):
        for i, (label, v) in enumerate(items):
            a = y + i * step
            text(42, a + 10, label, 10, INK, True)
            rect(193, a, 303, 12, PALE)
            rect(193, a, 303 * v / max(scale, 0.001), 12, TEAL)
            text(566, a + 10, f"{v:.2f}", 10, TEAL, True, right=True)

    heading(
        1,
        "STUDY DESIGN",
        "What the sample covers",
        f"{n} Shorts grouped by primary subject and storytelling format before measurement.",
    )
    body = [
        [t, *[str(len(subset(t, f))) for f in FORMATS], str(len(subset(t)))]
        for t in TOPICS
    ]
    body.append(["All subjects", *[str(len(subset(f=f))) for f in FORMATS], str(n)])
    table(
        165,
        ["SUBJECT", "EXPLANATORY", "DOCUMENTARY", "TOTAL"],
        body,
        [164, 130, 140, 94],
        29,
    )
    text(42, 379, "HOW TO READ THE GROUPS", 9, TEAL, True)
    for i, (label, line) in enumerate(
        [
            (
                "Explanatory",
                "Explains a mechanism, a cause or a hypothetical situation.",
            ),
            (
                "Documentary",
                "Follows a reported incident, person or experiment. This label does not verify the story.",
            ),
            (
                "Primary subject",
                "Each video appears once. A historical machine is History if its use in that period is central.",
            ),
            (
                "Sample selection",
                "Purposefully chosen references. The mix does not estimate the whole channel.",
            ),
        ]
    ):
        y = 409 + 54 * i
        text(42, y, label, 12, INK, True)
        text(42, y + 19, line, 10, GRAY)
    note(
        "MEASUREMENT COVERAGE",
        f"{n} videos, {sum(r['duration'] for r in rows)/60:.1f} minutes and {allstats['speech']} usable timed transcripts.",
        "Each video has equal weight in group means except for pooled shot lengths and sentence medians.",
    )
    pdf.showPage()
    heading(
        2,
        "EDITING",
        "How often the picture cuts",
        "Estimated abrupt edits. Duration and shot lengths are in seconds.",
    )
    grid(["duration", "count", "rate", "shot"], ["LENGTH", "CUTS", "CUTS/MIN", "SHOT"])
    note(
        "DETECTOR SENSITIVITY",
        f"Changing the spike test from 1.5x to 2.5x changes the average from {np.mean([r['sensitive'] for r in rows]):.2f} to {np.mean([r['strict'] for r in rows]):.2f} cuts.",
        "The main estimate uses 2x. Flashes can resemble cuts. Gradual transitions can be missed.",
    )
    pdf.showPage()
    heading(
        3,
        "CAMERA",
        "Camera movement",
        "Mean sustained movement events per video. Zoom and roll refer to visible changes in the image.",
    )
    grid(
        ["pan", "tilt", "zin", "out", "roll", "coverage"],
        ["PAN", "TILT", "IN", "OUT", "ROLL", "FIT %"],
    )
    note(
        "READING THE COUNTS",
        "A continuous movement counts once. Simultaneous pan and zoom count in both columns.",
        "Fit is the share of frame pairs with a reliable global transform. Low coverage can undercount motion.",
    )
    pdf.showPage()
    heading(
        4,
        "CAMERA",
        "Direction and frequency",
        "Average events per video across the full sample. Direction follows the apparent camera.",
    )
    labels = [
        "Pan left",
        "Pan right",
        "Tilt up",
        "Tilt down",
        "Zoom out",
        "Zoom in",
        "Roll",
    ]
    bars(178, list(zip(labels, allstats["moves"])), max(allstats["moves"]), 35)
    text(42, 444, "HOW MOVEMENTS ARE DETECTED", 9, TEAL, True)
    for i, line in enumerate(
        [
            "Track image features at 12 frames per second and fit one shared translation, scale and rotation.",
            "Accept at least 12 matching points, 55% inliers and 22% image coverage. Reject cuts between shots.",
            "Count motion above 9% of width or height per second, 8% log scale per second or 5 degrees per second.",
            "Require three samples in one direction. Bridge one brief dip between matching directions.",
            "A zoom-in includes apparent enlargement from a push-in. A pan may also be sideways tracking.",
        ]
    ):
        text(42, 474 + 29 * i, line, 10)
    note(
        "LIMITS OF SCREEN MOTION",
        f"Reliable motion fits covered {allstats['coverage']:.1f}% of sampled frame pairs on average.",
        "Foreground motion, animated backgrounds and reframing can imitate camera moves. No lens data is available.",
    )
    pdf.showPage()
    heading(
        5,
        "COLOR",
        "Color across the groups",
        "Mean brightness, HSV saturation and RGB-family pixel shares. All values are percentages.",
    )
    grid(
        ["brightness", "sat", *[lambda s, i=i: s["shares"][i] for i in [8, 4, 1, 0]]],
        ["LIGHT", "SAT.", "BLUE", "ORANGE", "GRAY", "BLACK"],
        [".1f"] * 6,
    )
    note(
        "SAMPLING",
        "Two color samples per second. Each family share is averaged across videos, irrespective of duration.",
        "The next page includes the complete distribution. Black, gray and white are separate from hue groups.",
    )
    pdf.showPage()
    heading(
        6,
        "COLOR",
        "The shared palette",
        "Bars show mean pixel share. Colored chips represent each family. The longest bar sets the scale.",
    )
    shares = allstats["shares"]
    order = np.argsort(-shares)
    bars(177, [(FAMILIES[i] + " (%)", shares[i]) for i in order], max(shares), 30)
    for j, i in enumerate(order):
        rect(153, 177 + j * 30, 25, 12, camera_color(i))
    text(42, 532, "DOMINANT FAMILIES BY SUBJECT", 9, TEAL, True)
    for i, (label, s) in enumerate(matrix[1:5]):
        text(42, 555 + i * 19, label, 10, INK, True)
        text(
            155,
            555 + i * 19,
            "     ".join(
                f"{FAMILIES[k]}  {s['shares'][k]:.1f}%"
                for k in np.argsort(-s["shares"])[:3]
            ),
            10,
        )
    note(
        "COLOR METHOD",
        "Values below 15% count as black. Low saturation below 15% separates gray and white at 85% value.",
        "Other pixels are assigned by hue. Subtitles, graphic overlays and black borders are included.",
    )
    pdf.showPage()
    heading(
        7,
        "NARRATION",
        "The pace of speech",
        "Words and phrases are means per video. Sentence lengths are medians in words.",
    )
    grid(
        ["words", "wpm", "phrases", "sentence", "opening", "ending"],
        ["WORDS", "WPM", "PHRASES", "SENT.", "OPEN", "END"],
        [".1f"] * 6,
        True,
    )
    gaps = [g for r in rows for g in r.get("gaps", [])]
    note(
        "WORD TIMINGS",
        (
            f"A gap of {pause:g}s separates phrases. Median internal gap: {np.median(gaps):.2f}s."
            if gaps
            else "No qualifying internal pause."
        ),
        "Speech rate includes pauses. Results depend on automatic word alignment and punctuation.",
    )
    pdf.showPage()
    heading(
        8,
        "SCRIPT STRUCTURE",
        "How the scripts unfold",
        "Share of usable transcripts matching each cue, in percent. One recording can match several cues.",
    )
    grid(
        [lambda s, i=i: 100 * s["cues"][i] if s["speech"] else None for i in range(6)],
        ["THIRD", "YOU", "TURN", "ORDER", "CAUSE", "ASK"],
        [".0f"] * 6,
        True,
    )
    note(
        "FROM OPENING TO EXPLANATION",
        "Third and You flag pronouns in the opening. Turn and Order flag contrast and sequence in the middle.",
        "Cause flags explanation cues anywhere. Ask checks question marks. These are wording cues, not proof of intent.",
    )
    pdf.showPage()
    heading(
        9,
        "WRITING PATTERNS",
        "Two ways into a story",
        "The sequence counts below require the cues to appear in the same script, in the stated order.",
    )
    spoken = [r for r in rows if "cues" in r]

    def share(f, predicate):
        cohort = [r for r in spoken if not f or r["format"] == f]
        if not cohort:
            return "-"
        k = sum(bool(predicate(r)) for r in cohort)
        return f"{k}/{len(cohort)}   ({100*k/len(cohort):.0f}%)"

    checks = [
        ("Third-person opening", lambda r: r["cues"][0]),
        ("Third person, then contrast", lambda r: r["cues"][0] and r["cues"][2]),
        ("Direct address in opening", lambda r: r["cues"][1]),
        ("Direct address, then contrast", lambda r: r["cues"][1] and r["cues"][2]),
        ("Question anywhere", lambda r: r["cues"][5]),
        ('Explicit "you see" pivot', lambda r: r["cues"][6]),
        ("Ending under 10 words", lambda r: r["sentences"][-1] < 10),
        ("Closing engagement cue", lambda r: r["cues"][7]),
    ]
    table(
        166,
        ["WORDING PATTERN", "EXPLANATORY", "DOCUMENTARY", "ALL"],
        [[label, *[share(f, fn) for f in [*FORMATS, None]]] for label, fn in checks],
        [201, 116, 116, 95],
        27,
    )
    text(42, 442, "DOCUMENTARY   /   A PERSON IN A CHANGING SITUATION", 9, TEAL, True)
    text(
        42,
        464,
        "Start with an action already in progress. Introduce the constraint that changes what can happen next.",
        10,
    )
    text(
        42,
        481,
        "One useful ending is the consequence of that constraint. The payoff can be a reversal or a resolution.",
        10,
    )
    text(42, 517, "EXPLANATORY   /   A VISIBLE CHANGE AND ITS CAUSE", 9, TEAL, True)
    text(
        42,
        539,
        "Show a familiar action or invite the viewer into a scenario. Trace the hidden mechanism step by step.",
        10,
    )
    text(
        42,
        556,
        "Return to the opening image so the viewer can see why the result follows. These are writing suggestions.",
        10,
    )
    text(
        42,
        595,
        "Third person checks he, she, his, her, they or their. Direct address checks you or your.",
        9,
        GRAY,
    )
    text(
        42,
        611,
        "Contrast checks but, yet, however or instead. Engagement checks subscribe, follow or hit like.",
        9,
        GRAY,
    )
    note(
        "INTERPRETATION",
        "The middle excludes the opening and closing sentences. Cause checks because, meaning, which is why or you see.",
        "Order checks then, until or finally. Recognition and punctuation errors can shift cue counts. No retention data was used.",
    )
    pdf.showPage()
    heading(
        10,
        "METHODS",
        "What the averages mean",
        "A common sampling rate puts all selected videos on the same footing.",
    )
    checks = [
        (
            "01   Grouping",
            "Assign one primary topic and one format before measuring any group.",
            "Mixed cases follow the main lesson. Hypothetical demonstrations are explanatory.",
        ),
        (
            "02   Editing",
            f"Sample at 12 fps. Look for a grayscale change of at least {threshold:g}% and twice the nearby average.",
            "Require a failed global fit. Separate boundaries by at least 0.25 s. Shot length pools all estimated shots.",
        ),
        (
            "03   Motion",
            "Fit a similarity transform to tracked features. Correct translation for scale and rotation around the center.",
            "Counts include simultaneous directions on different axes. A static camera can still produce image motion.",
        ),
        (
            "04   Color",
            "Average brightness, saturation and contrast over sampled frames. Give each video equal weight.",
            "Palette chips illustrate hue families. The distribution uses pixels sampled at 2 fps, including text and borders.",
        ),
        (
            "05   Speech",
            f"Measure {len(spoken)} transcripts. A gap of {pause:g}s starts a new phrase. Pauses are included in WPM.",
            "Opening and closing medians use one sentence per script. Other sentence medians pool all sentences.",
        ),
        (
            "06   Limits",
            "Compare similar formats before drawing conclusions about a topic. Group sizes and runtimes differ.",
            "The video inventory identifies exclusions, source links and which references have usable narration.",
        ),
    ]
    for i, (label, a, b) in enumerate(checks):
        y = 179 + i * 75
        text(42, y, label, 12, TEAL, True)
        text(42, y + 21, a, 10)
        text(42, y + 38, b, 10, GRAY)
    note(
        "SCOPE OF THIS REPORT",
        "These are descriptive averages for the selected references. They are not targets for a new production.",
        "The source list is separate from this report. No individual transcript or beat timeline is reproduced.",
    )
    pdf.showPage()
    pdf.save()


def camera_color(i):
    from collection_report import SWATCH

    return SWATCH[i]
