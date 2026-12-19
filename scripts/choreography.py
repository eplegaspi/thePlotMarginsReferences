"""Aggregate word-anchored motion study. Cue pairs index segment and word, both zero-based."""

import json, os, tempfile
from collections import Counter, namedtuple
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import camera, grouped, reflib
from analyze import ROOT, layout, TEAL, GRAY, INK, PALE, DARK, GOLD, PAPER
from collection_report import FAMILIES, SWATCH

F = camera.FPS
MOVES = ["Pan", "Tilt", "Push", "Pull", "Roll"]
KINDS = MOVES + ["Hold", "Cut"]
STAGES = [
    "Hook",
    "Context",
    "Object",
    "Rule / cause",
    "Escalation",
    "Surprise",
    "Reveal",
    "Ending",
]
TARGET = [
    "Push",
    "Pull",
    "Pan",
    "Push",
    "Rising push",
    "Fast start",
    "Pull",
    "Hold / scale / cut",
]
Event = namedtuple("Event", "start end kind strength shape")


def profile(s):
    if len(s) < 6:
        return "Short"
    a, b, c = [np.mean(v) for v in np.array_split(s, 3)]
    if b > 1.3 * max(a, c):
        return "Rise + fall"
    if b * 1.3 < min(a, c):
        return "Dip"
    if c > 1.3 * a:
        return "Ease in"
    if a > 1.3 * c:
        return "Ease out"
    return "Steady" if max(a, b, c) <= 1.3 * min(a, b, c) else "Mixed"


def detect(speed, cuts):
    v = speed / np.array([0.09, 0.09, 0.08, 5])
    ok = np.isfinite(v).all(axis=1)
    events = [Event(t, t, "Cut", 0, "") for t in cuts]
    for t in cuts:
        ok[int(np.ceil(t * F)) : int(np.ceil(t * F)) + 1] = False
    for k in range(5):
        x = v[:, k] if k < 4 else (np.max(abs(v), axis=1) < 1).astype(float)
        signs = np.where(ok & (abs(x) >= 1), np.sign(x), 0)
        ix = np.flatnonzero(np.diff(np.r_[0, signs, 0]))
        for i, j in zip(ix, ix[1:]):
            if not signs[i] or j - i < 3:
                continue
            kind = ["Pan", "Tilt", "Push" if signs[i] > 0 else "Pull", "Roll", "Hold"][
                k
            ]
            s = abs(x[i:j])
            events.append(
                Event(max(0, i - 1) / F, (j - 1) / F, kind, np.mean(s[:2]), profile(s))
            )
    return sorted(events, key=lambda e: (e.start, -e.strength))


def motifs(events, n=3):
    out = Counter()
    chain = []
    end = last = -10
    for e in events:
        if e.start == last:
            continue
        last = e.start
        if e.start - end > 0.75:
            chain = []
        end = max(end, e.end)
        if chain and e.kind == chain[-1]:
            continue
        chain.append(e.kind)
        if len(chain) >= n:
            out[tuple(chain[-n:])] += 1
        if e.kind == "Cut":
            chain = ["Cut"]
            end = e.end
    return out


def read(r, cache, pause):
    assets = {a["role"]: a for a in r["assets"]}

    def asset(k):
        a = assets[k]
        p = ROOT / a["path"]
        if reflib.sha256_file(p) != a["sha256"]:
            raise ValueError(p)
        return p

    file = cache / (assets["video"]["sha256"] + ".npz")
    if not file.exists():
        d = camera.scan(asset("video"), trace=True)
        np.savez_compressed(
            file, speed=d.pop("velocity"), hist=d.pop("hist"), metrics=json.dumps(d)
        )
    m = grouped.measure(r, 12, pause, cache)
    t = m["duration"]
    cuts = [
        x
        for x in json.loads(asset("imported_measures").read_text())["cuts"]["times_s"]
        if 0 < x < t
    ]
    with np.load(file) as z:
        ev = detect(z["speed"], cuts)
    a = json.loads(asset("transcript").read_text())["segments"]
    pairs = json.loads(Path(__file__).with_name("story_cues.json").read_text())[r["id"]]
    anchors = (
        [0]
        + [a[p[0]]["words"][p[1]]["start"] if p else None for p in pairs]
        + [a[-1]["words"][0]["start"]]
    )
    if any(x is not None and not 0 <= x < t for x in anchors):
        raise ValueError(r["id"])
    m.update(
        ev=ev,
        anchors=anchors,
        counts=Counter(e.kind for e in ev),
        seq=motifs(ev),
        count=len(cuts),
        rate=60 * len(cuts) / t,
        spans=np.diff([0, *cuts, t]),
        hook=" ".join(w["word"].strip() for s in a for w in s["words"])
        .lower()
        .startswith("in this town"),
    )
    return m


def hits(r, i, t):
    def match(e):
        if i == 4:
            return e.kind == "Push" and e.shape == "Ease in"
        if i == 5:
            return e.kind in MOVES and e.strength >= 3
        if i == 7:
            return e.kind in ["Push", "Pull", "Cut", "Hold"]
        return e.kind == TARGET[i]

    return [
        e
        for e in r["ev"]
        if match(e)
        and (
            t - 1 <= e.start <= t + 1
            or (i == 7 and e.kind == "Hold" and e.start < t < e.end)
        )
    ]


def offsets(r):
    # Assign each onset and word at most once.
    candidates = sorted(
        (abs(e.start - t), t, e.start, i)
        for i, t in enumerate(r["anchors"])
        if 0 < i < 7 and t is not None
        for e in r["ev"]
        if e.kind in MOVES and abs(e.start - t) <= 1.5
    )
    words = set()
    moves = set()
    result = []
    for _, t, s, i in candidates:
        if t in words or s in moves:
            continue
        words.add(t)
        moves.add(s)
        result.append((i, s - t))
    return result


def generate(name, pause=0.35, cache=None):
    records = sorted(
        [
            r
            for r in reflib.Library(ROOT).by_id.values()
            if name in r.get("collections", [])
        ],
        key=lambda r: r["id"],
    )
    dest = ROOT / "research" / "collections" / name / "analysis.pdf"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with reflib.Lock(ROOT, name="story-report"), tempfile.TemporaryDirectory(
        dir=ROOT / ".locks"
    ) as tmp:
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows = list(pool.map(lambda r: read(r, cache or Path(tmp), pause), records))
        p = Path(tmp) / "report.pdf"
        render(rows, p, pause)
        os.replace(p, dest)
    print(dest)


def render(rows, dest, pause):
    n = len(rows)
    pdf, page, text, rect, table = layout(
        dest, "RIDICULOUS STORY    /    ZAYLENTO.YT     +     CAMERA AND NARRATION", 10
    )

    def start(title, label):
        page(title, label, f"{n} SHORTS   /   TIKTOK")

    def note(y, heading, *lines):
        text(42, y, heading, 13, TEAL, True)
        for j, line in enumerate(lines):
            text(42, y + 20 + j * 15, line, 10)

    def bar(y, label, v, total=100, suffix="%"):
        text(42, y, label, 10, INK, True, width=126)
        rect(179, y - 9, 326, 10, "#E3E3D8")
        rect(179, y - 9, 326 * v / total, 10, TEAL)
        text(568, y, f"{v:.1f}{suffix}", 10, INK, True, right=True)

    def f(v):
        return f"{v:.1f}"

    def group(k):
        return [
            (a, [r for r in rows if r[k] == a]) for a in sorted({r[k] for r in rows})
        ]

    groups = [("All stories", rows)] + group("classification") + group("format")
    summaries = [(a, grouped.summarize(g)) for a, g in groups]
    m = summaries[0][1]
    events = [e for r in rows for e in r["ev"]]

    def rate(g, k):
        return np.mean([r["counts"][k] for r in g])

    def count(i):
        return sum(
            bool(hits(r, i, r["anchors"][i])) for r in rows if r["anchors"][i] != None
        )

    start(
        "When the camera moves",
        "01    /    RIDICULOUS STORY     +     COLLECTION FINDINGS",
    )
    rect(42, 134, 528, 117, DARK, 6)
    text(60, 164, "OPENING SECOND    /    INWARD MOVEMENT", 10, GOLD, True)
    text(60, 212, f"{count(0)} of {n}", 35, PAPER, True)
    text(267, 198, "stories start a push within one second.", 13, PAPER, True)
    text(267, 220, "The opening is the clearest shared cue.", 11, PAPER)
    note(
        286,
        "Cut often. Give the image time to settle.",
        f"The average story runs {m['duration']:.1f} seconds, with {m['count']:.1f} cuts and {rate(rows,'Push'):.1f} inward moves.",
        "The most frequent three-step pattern is a cut, a stable frame, then another cut.",
        "A push is a useful opening option. A pull-back at the reveal is much less consistent.",
    )
    table(
        365,
        ["Story group", "Videos", "Seconds", "Cuts", "Pushes", "Words/min"],
        [
            [
                a,
                s["n"],
                f(s["duration"]),
                f(s["count"]),
                f(rate(g, "Push")),
                f(s["wpm"]),
            ]
            for (a, g), (_, s) in zip(groups, summaries)
        ],
        [124, 65, 83, 69, 86, 101],
    )
    note(
        590,
        "Two ways to read the same collection",
        "Premise groups separate physical threats, social rules and surreal worlds. Ending style splits open",
        "continuations from resolved stories, including comic stings. Each clip appears once in each split.",
        "These are fictional scenarios. The factual topic and documentary labels would obscure the differences.",
    )
    note(
        696,
        "Reading the evidence",
        f"All {n} stories have timed speech. Motion fits cover {m['coverage']:.1f}% of sampled transitions. Missing fits stay unknown.",
    )
    pdf.showPage()
    start("Eight camera hypotheses", "02    /    NARRATION     +     ACTION")
    data = []
    for i, label in enumerate(STAGES):
        g = [r for r in rows if r["anchors"][i] != None]
        base = (
            np.mean(
                [
                    bool(hits(r, i, t))
                    for r in g
                    for t in np.linspace(0 if i == 0 else 1, r["duration"] - 1, 100)
                ]
            )
            if i
            else np.mean(
                [
                    any(e.kind == "Push" and t <= e.start <= t + 1 for e in r["ev"])
                    for r in g
                    for t in np.linspace(0, r["duration"] - 1, 100)
                ]
            )
        )
        data.append(
            [
                label,
                TARGET[i],
                f"{count(i)} / {len(g)}",
                f"{count(i)/len(g):.0%}",
                f"{base:.0%}",
                f"{100*(count(i)/len(g)-base):+.0f}",
            ]
        )
    table(
        140,
        ["Spoken cue", "Motion test", "Hits", "Rate", "Typical", "Gap (pp)"],
        data,
        [99, 134, 67, 67, 79, 82],
        29,
    )
    note(
        435,
        "What counts as a match?",
        "One selected cue per stage per story, where identifiable. A move must start within one second either",
        "side of the cue word. The hook uses the first second only. Ending uses the last transcript segment",
        "onset and also accepts a hold already underway. A cut here means a nearby edit, not the file ending.",
    )
    note(
        526,
        "How often would this happen elsewhere?",
        "Typical is the mean hit rate at 100 evenly spaced times per eligible clip, using the same window size.",
        "The gap is measured in percentage points. These descriptive comparisons share stories and windows.",
        "The broad ending test fires almost everywhere. Its high hit count tells us little about timing.",
    )
    note(
        617,
        "Interpretation limits",
        "A rising push must gain over 30% between outer thirds and pass the shape rules on page 4.",
        "A fast start averages at least three times its axis threshold over two samples. Context tests scale",
        "decrease only. A cut directly to a wide view can escape this test. Page 9 checks what was in frame.",
    )
    pdf.showPage()
    start("Before, on or after the word", "03    /    TIMING     +     SPOKEN CUES")
    off = [x for r in rows for x in offsets(r)]

    def split(v):
        return [
            sum(t < -0.25 for t in v),
            sum(abs(t) <= 0.25 for t in v),
            sum(t > 0.25 for t in v),
        ]

    for j, (k, c) in enumerate(
        zip(["Before", "Within 250 ms", "After"], split([t for _, t in off]))
    ):
        bar(163 + 33 * j, k, 100 * c / len(off))
    note(
        273,
        f"{len(off)} matched cue words across {n} stories",
        "Offsets use camera onset minus word onset. Negative values mean the camera leads. The center",
        "band allows for transcript uncertainty and 12 Hz video sampling. It does not imply exact synchronization.",
    )
    data = []
    for i in range(1, 7):
        ts = [t for j, t in off if j == i]
        data.append(
            [
                STAGES[i],
                sum(r["anchors"][i] != None for r in rows),
                len(ts),
                *split(ts),
                f"{np.median(ts):+.2f} s" if ts else "-",
            ]
        )
    table(
        341,
        ["Moment", "Cues", "Paired", "Before", "On", "After", "Median"],
        data,
        [105, 62, 67, 75, 53, 67, 99],
        28,
    )
    note(
        579,
        "Pairing rule",
        "Choose the nearest available movement onset within 1.5 seconds, resolving closest pairs first.",
        "Each word time and movement time can be used once per story. Simultaneous axes count once.",
        "Two stages can share a word. In a tie the earlier table row wins. Unpaired cues remain in the cue total.",
    )
    note(
        676,
        "Why the counts differ from page 2",
        "This test includes any motion direction and excludes cuts, holds and opening or closing boundaries.",
        "A nearby move may follow another action in the scene. Timing alone cannot establish intent.",
    )
    pdf.showPage()
    start("Motion, rest and speed", "04    /    DURATION     +     EASING")

    def duration(k):
        x = [e.end - e.start for e in events if e.kind == k]
        return [
            k,
            len(x),
            f"{np.mean(x):.2f}",
            *[f"{p:.2f}" for p in np.percentile(x, [25, 50, 75])],
        ]

    table(
        139,
        ["Event", "Total", "Mean (s)", "P25", "Median", "P75"],
        [duration(k) for k in KINDS[:-1]],
        [104, 86, 93, 80, 85, 80],
    )
    active = Counter(e.shape for e in events if e.kind in MOVES)
    size = sum(active.values()) - active["Short"]
    note(
        361,
        f"Speed profiles   /   {size} moves lasting at least half a second",
        f"Compare mean absolute speed in thirds. The {active['Short']} shorter moves are excluded from this chart.",
    )
    for j, k in enumerate(
        ["Steady", "Ease in", "Ease out", "Rise + fall", "Dip", "Mixed"]
    ):
        bar(421 + j * 32, k, 100 * active[k] / size)
    note(
        624,
        "Reading the curves",
        "A middle third over 30% faster than both ends marks rise and fall. The reverse marks a dip.",
        "Otherwise, an end over 30% faster marks ease in, a faster beginning marks ease out. Steady means",
        "all thirds lie within a factor of 1.3. Rest is a measured hold, including holds at shot boundaries.",
        "These shapes describe screen speed. They cannot recover the animator’s keyframes.",
    )
    pdf.showPage()
    start("Where movement concentrates", "05    /    NORMALIZED TIMELINE")
    note(
        148,
        "Average event starts per story in each fifth",
        "Each clip contributes equally. Darker cells mean more starts relative to the busiest fifth in that row.",
        "Read the values across rows to compare volume. A sustained move counts only when it begins.",
    )
    for j in range(5):
        text(149 + j * 85, 229, f"{20*j}-{20*(j+1)}%", 10, GRAY, True)
    for i, k in enumerate(KINDS):
        bins = np.mean(
            [
                np.histogram(
                    [e.start / r["duration"] for e in r["ev"] if e.kind == k],
                    np.linspace(0, 1, 6),
                )[0]
                for r in rows
            ],
            axis=0,
        )
        y = 243 + i * 45
        text(42, y + 26, k, 11, INK, True)
        for j, val in enumerate(bins):
            idx = int(4 * (val - min(bins)) / max(0.00001, np.ptp(bins)))
            x = 143 + j * 85
            rect(
                x, y, 82, 42, ["#E5EEE5", "#B8DBD0", "#7BB8AC", "#347D79", DARK][idx], 3
            )
            text(x + 25, y + 26, f"{val:.2f}", 11, PAPER if idx >= 3 else INK, True)
    note(
        595,
        "Start counts and screen time answer different questions",
        "A half-second pan and a two-second pan each add one start. A pull and a pan can begin together.",
        "Small differences can appear dark because each row has its own scale. Check the numbers first.",
    )
    note(
        685,
        "How to map this onto a cut",
        "On a 120-second timeline, each column spans 24 seconds. On a 150-second timeline, each spans 30.",
    )
    pdf.showPage()
    start("Recurring shot sequences", "06    /    PREMISE     +     ENDING STYLE")

    def top(g):
        c = sum((r["seq"] for r in g), Counter())
        return [(k, v, sum(k in r["seq"] for r in g)) for k, v in c.most_common()]

    table(
        140,
        ["Sequence in onset order", "Occurrences", "Stories"],
        [["  >  ".join(k), v, f"{h} / {n}"] for k, v, h in top(rows)[:6]],
        [295, 123, 110],
    )
    note(
        358,
        "Most common sequences containing movement",
        "Each cell gives the sequence and total occurrences. Pure hold and cut patterns are excluded below.",
    )
    table(
        410,
        ["Group", "N", "First", "Second"],
        [
            [
                a,
                len(g),
                *[
                    " > ".join(k) + f"   ({v})"
                    for k, v, _ in top(g)
                    if any(z in MOVES for z in k)
                ][:2],
            ]
            for a, g in groups
        ],
        [102, 36, 195, 195],
        29,
    )
    note(
        648,
        "Counting rule",
        "Overlapping triples count. Collapse repeated labels and keep the strongest relative onset in a tie.",
        "A cut ends a chain and can start the next one. Break after gaps over 0.75 s. A long clip can contribute",
        "more triples, so the upper table also counts distinct stories containing each sequence.",
    )
    pdf.showPage()
    start(
        "Editing rhythm by group", "07    /    SHOT LENGTH     +     CAMERA FREQUENCY"
    )
    table(
        139,
        ["Group", "N", "Cuts", "Cuts/min", "Shot mean", "Median", "Fit"],
        [
            [
                a,
                len(g),
                f(s["count"]),
                f(s["rate"]),
                f"{s['shot']:.2f} s",
                f"{np.median(np.concatenate([r['spans'] for r in g])):.2f} s",
                f(s["coverage"]) + "%",
            ]
            for (a, g), (_, s) in zip(groups, summaries)
        ],
        [109, 44, 62, 77, 88, 79, 69],
    )
    note(
        355,
        "Mean event counts per video",
        "A diagonal move can register on two axes. Push and pull describe apparent enlargement and shrinkage.",
    )
    table(
        408,
        ["Group", *KINDS[:-1]],
        [[a, *[f(rate(g, k)) for k in KINDS[:-1]]] for a, g in groups],
        [120] + [68] * 6,
    )
    # Fully bounded rest between active runs in the same shot
    rests = []
    for r in rows:
        ends = {round(e.end, 4) for e in r["ev"] if e.kind in MOVES}
        starts = {round(e.start, 4) for e in r["ev"] if e.kind in MOVES}
        rests.extend(
            e.end - e.start
            for e in r["ev"]
            if e.kind == "Hold"
            and round(e.start, 4) in ends
            and round(e.end, 4) in starts
        )
    note(
        633,
        "Rest between two movements",
        f"{len(rests)} holds directly touch a move on both sides. Their mean is {np.mean(rests):.2f} s and median is {np.median(rests):.2f} s.",
        "This strict subset excludes shot-edge pauses and tracking gaps. Shot length pools all intervals",
        "between imported edit boundaries. Fit is the mean share of valid frame-to-frame estimates.",
    )
    pdf.showPage()
    start("Palette and contrast", "08    /    COLOR     +     LIGHT")
    x = 42
    for j in np.argsort(-m["shares"]):
        w = 528 * m["shares"][j] / 100
        rect(x, 139, w, 48, SWATCH[j])
        x += w
    for i, j in enumerate(np.argsort(-m["shares"])):
        x = 42 + 270 * (i // 6)
        y = 221 + 29 * (i % 6)
        rect(x, y - 11, 16, 13, SWATCH[j])
        text(x + 25, y, FAMILIES[j], 10, INK, True)
        text(x + 218, y, f(m["shares"][j]) + "%", 10, TEAL, True, right=True)
    note(
        423,
        "Equal weight per story",
        "Swatches identify hue families. The strip shows mean pixel share, including captions and overlays.",
    )
    table(
        471,
        ["Group", "Blue %", "Orange %", "Light", "Saturation", "Contrast"],
        [
            [
                a,
                *[
                    f(v)
                    for v in [
                        s["shares"][8],
                        s["shares"][4],
                        s["brightness"],
                        s["sat"],
                        s["contrast"],
                    ]
                ],
            ]
            for a, s in summaries
        ],
        [114, 70, 85, 74, 97, 88],
    )
    text(
        42,
        689,
        "Light is mean grayscale intensity. Contrast is the average within-frame grayscale standard deviation.",
        10,
    )
    text(
        42,
        706,
        "Saturation uses HSV. All three are on a 0-100 scale relative to an 8-bit channel.",
        10,
    )
    pdf.showPage()
    start("How the script works", "09    /    SPEECH     +     VISUAL CHECKS")
    table(
        139,
        ["Group", "Words", "WPM", "Phrases", "Opening", "Sentence", "Ending"],
        [
            [
                a,
                *[
                    f(s[k])
                    for k in [
                        "words",
                        "wpm",
                        "phrases",
                        "opening",
                        "sentence",
                        "ending",
                    ]
                ],
            ]
            for a, s in summaries
        ],
        [109, 65, 62, 73, 73, 78, 68],
    )
    text(
        42,
        342,
        f"Phrases split at pauses of {pause:.2f} s. Last three columns give median words per sentence. WPM includes silence.",
        9,
        GRAY,
    )
    note(
        380,
        "01    Establish the impossible rule immediately",
        f"{sum(r['hook'] for r in rows)} of {n} openings use the same three-word town introduction. The next detail translates the rule",
        "into daily life, often through a cost, a prohibition or a survival tactic. A personal problem follows.",
    )
    note(
        460,
        "02    Break the routine, then change what the rule means",
        f"Contrast markers occur in {m['cues'][2]*100:.0f}% of script middles. {m['cues'][5]*100:.0f}% of transcripts contain a question.",
        "A failed safeguard or an exception turns explanation into action. Open endings leave a consequence",
        "pending. Resolved endings pay off the premise with a solution, reversal or joke.",
    )
    note(
        558,
        "03    Check what the camera actually shows",
        "Frame pairs at the first matched pan for each of seven object cues show several different uses.",
        "A vehicle comes into view, but a monitor wall already fills the shot in another case. A pan near a",
        "noun cannot establish that the camera aimed at it. Rule-linked pushes also frame people and places.",
    )
    note(
        657,
        "04    Use the extra space deliberately",
        "One matched pull reveals more of a photograph. Another widens a crowd already in view.",
        "Treat widening as an option when new context matters. Most sampled reveals had no nearby pull.",
    )
    pdf.showPage()
    start("Evidence and limitations", "10    /    METHODS     +     REPRODUCTION")
    for j, (h, lines) in enumerate(
        [
            (
                "Source and grouping",
                [
                    "Local copies of 22 Zaylento TikToks, their supplied word timestamps and precomputed cut times.",
                    "All speech was usable. Premise and ending are editorial classifications. The same creator and",
                    "recurring story worlds limit generalization. Group sizes differ, and episodes can be related.",
                ],
            ),
            (
                "Screen motion",
                [
                    "FFmpeg samples 162 x 288 frames at 12 Hz. OpenCV tracks corners and fits a partial affine map.",
                    "Require at least 12 inliers, 55% agreement and 22% spatial coverage. A subject filling the frame",
                    "can imitate camera motion. Scale cannot distinguish lens zoom from a physical move.",
                ],
            ),
            (
                "Detection thresholds",
                [
                    "Require three consecutive valid samples in one direction. Pan and tilt need 9% of the corresponding",
                    "frame dimension per second, scale needs 0.08 log units/s and roll needs 5 degrees/s. Holds stay",
                    "below all limits. Imported cuts split runs. Fit failures can shorten events or conceal movement.",
                ],
            ),
            (
                "Narration and visual review",
                [
                    "One editorial word selection per identifiable interior stage, made from the transcript before matching.",
                    "Rule includes fictional cause and effect. Escalation raises the stakes. Surprise marks a disruption.",
                    "Reveal adds withheld information. First matched object, rule and reveal pairs were visually reviewed.",
                ],
            ),
            (
                "Interpretation",
                [
                    "The first word of the final transcript segment approximates the ending. It may fall inside a sentence.",
                    "Cut times and word boundaries are estimates. Different thresholds will change counts. No claim",
                    "of statistical significance, narrative intent or audience retention follows from these associations.",
                ],
            ),
            (
                "Rebuild locally",
                [
                    "Run python analysis.py --collection ridiculous-story --grouped from the repository environment.",
                    "Cue indices are in scripts/story_cues.json. Source links are in LIBRARY.md. No API is needed.",
                    "The report contains aggregate findings only. The source files remain intact.",
                ],
            ),
        ]
    ):
        note(149 + 99 * j, h, *lines)
    pdf.showPage()
    pdf.save()
