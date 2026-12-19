"""Collection-wide statistics. Pool measurements in memory, publish one PDF."""

import colorsys
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import analyze
import reflib

ROOT = analyze.ROOT
FAMILIES = [
    "Black",
    "Gray",
    "White",
    "Red",
    "Orange",
    "Yellow",
    "Green",
    "Cyan",
    "Blue",
    "Violet",
    "Pink",
]
SWATCH = [
    "#212329",
    "#878680",
    "#FFFEF6",
    "#BD4841",
    "#D48243",
    "#D7B648",
    "#54875D",
    "#439FA9",
    "#406FA4",
    "#8B60A4",
    "#C15A86",
]


def pixels(path):
    # Reduce RGB to a 32 x 32 x 32 histogram. No images or source rows are persisted.
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "3",
        "-filter_threads",
        "1",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-vf",
        "fps=2,scale=90:160:flags=area",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    total = np.zeros(32768, dtype=np.int64)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        while raw := proc.stdout.read(90 * 160 * 3 * 16):
            rgb = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32) // 8
            total += np.bincount(rgb @ [1024, 32, 1], minlength=len(total))
    if proc.returncode or total.sum() == 0:
        raise ValueError("Color sampling failed")
    return total / total.sum(), int(total.sum() // 14400)


def palette(files):
    hist = np.zeros(32768)
    samples = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i, (values, n) in enumerate(pool.map(pixels, files), 1):
            hist += values / len(files)
            samples += n
            if i % 10 == 0:
                print(f"Color sampling: {i}/{len(files)}", flush=True)
    return histogram_palette(hist, samples)


def histogram_palette(hist, samples):
    shares = np.zeros(len(FAMILIES))
    rgb_sum = np.zeros((len(FAMILIES), 3))
    for k, p in enumerate(hist):
        if p == 0:
            continue
        rgb = np.array(np.unravel_index(k, (32, 32, 32))) * 8 + 4
        h, s, v = colorsys.rgb_to_hsv(*(rgb / 255))
        if v < 0.15:
            idx = 0
        elif s < 0.15:
            idx = 2 if v >= 0.85 else 1
        else:
            idx = [3, 4, 5, 6, 7, 8, 9, 10, 3][
                np.searchsorted(
                    [15, 45, 70, 165, 195, 255, 285, 345], h * 360, side="right"
                )
            ]
        shares[idx] += p
        rgb_sum[idx] += p * rgb
    swatches = [
        "#%02X%02X%02X" % tuple(np.rint(rgb_sum[i] / v).astype(int)) if v else SWATCH[i]
        for i, v in enumerate(shares)
    ]
    return dict(shares=(shares * 100).tolist(), colors=swatches, samples=samples)


def pool(files, threshold, pause):
    """Use previously measured evidence when the complete collection has it."""
    import re

    lib = reflib.Library(ROOT) if (ROOT / reflib.CATALOG_REL).is_file() else None
    roles = ("imported_evidence", "imported_frames", "imported_picture")
    indexed = lib is not None and all(
        p.parent.name in lib.by_id
        and p == lib.asset_path(lib.get(p.parent.name), "video")
        and all(lib.asset(lib.get(p.parent.name), role) for role in roles)
        for p in files
    )
    values = {
        k: []
        for k in [
            "duration",
            "cuts",
            "rate",
            "strict",
            "brightness",
            "saturation",
            "contrast",
            "words",
            "speed",
            "phrases",
            "length",
            "sentence",
            "opening",
            "ending",
        ]
    }
    bins = np.zeros(5, dtype=int)
    all_lengths = []
    internal = []
    hits = np.zeros(6, dtype=int)
    frames = 0
    no_cut = 0
    near_count = 0
    later_starts = 0
    spikes = []
    soft = []
    hard = []
    for path in files:
        if indexed:
            record = lib.get(path.parent.name)

            def source(role):
                asset = lib.asset(record, role)
                p = lib.asset_path(record, role)
                if reflib.sha256_file(p) != asset["sha256"]:
                    raise ValueError("Imported evidence failed verification")
                return p

            evidence = json.loads(source(roles[0]).read_text())
            if (
                evidence["sha256"] != lib.asset(record, "video")["sha256"]
                or reflib.sha256_file(path) != evidence["sha256"]
            ):
                raise ValueError("Evidence does not match video")
            duration = evidence["duration_observed_s"]
            values["strict"].append(len(evidence["cut_candidates"]))
            with source(roles[1]).open() as stream:
                points = [
                    (row["t"], row.get("pixel_delta", 0) * 100)
                    for row in map(json.loads, stream)
                ]
            if len(points) != evidence["decoded_frames"]:
                raise ValueError("Incomplete frame coverage")
            times, change = np.array(points).T
            picture = json.loads(source(roles[2]).read_text())
            color = (
                np.mean(
                    [
                        [f["luma"], f["saturation"], f["contrast"]]
                        for f in picture["frames"]
                    ],
                    axis=0,
                )
                * 100
            )
        else:
            _, _, duration, times, data, *_ = analyze.measure(path, threshold)
            change = data[0]
            color = [data[i].mean() for i in [1, 3, 2]]
        frames += len(times)

        def isolated(factor):
            result = []
            for i in np.flatnonzero(change >= threshold):
                neighborhood = np.r_[change[max(1, i - 4) : i], change[i + 1 : i + 5]]
                if not neighborhood.size or change[i] < factor * neighborhood.mean():
                    continue
                if not result or times[i] - result[-1] >= 0.2:
                    result.append(times[i])
            return result

        spikes.append(len(analyze.detect_cuts(times, change, threshold)))
        soft.append(len(isolated(2)))
        hard.append(len(isolated(3)))
        cuts = isolated(2.5)
        no_cut += not cuts
        lengths = np.diff([0, *cuts, duration])
        all_lengths.extend(lengths)
        bins += np.histogram(lengths, bins=[0, 1, 2, 4, 8, np.inf])[0]
        for k, x in zip(
            ["duration", "cuts", "rate", "brightness", "saturation", "contrast"],
            [duration, len(cuts), 60 * len(cuts) / duration, *color],
        ):
            values[k].append(x)
        transcript = analyze.transcript(path)
        words = [
            w
            for w in transcript.get("words", [])
            if float(w["start"]) < duration and w["text"].strip()
        ]
        if not words:
            continue
        groups = analyze.group_beats(words, pause)
        later_starts += len(groups) - 1
        near_count += sum(any(abs(g[0] - t) <= 0.30 for t in cuts) for g in groups[1:])
        internal.extend(b[0] - a[1] for a, b in zip(groups, groups[1:]))
        for k, x in zip(
            ["words", "speed", "phrases", "length"],
            [
                len(words),
                60 * len(words) / duration,
                len(groups),
                len(words) / len(groups),
            ],
        ):
            values[k].append(x)
        text = transcript.get("text") or " ".join(w["text"] for w in words)
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
        sizes = [len(re.findall(r"\b\w+(?:['’]\w+)*\b", s)) for s in sentences]
        values["sentence"].append(np.mean(sizes))
        values["opening"].append(sizes[0])
        values["ending"].append(sizes[-1])
        mid = " ".join(sentences[1:-1])
        flags = [
            r"\b(he|she|his|her|they|their)\b",
            r"\byou(r)?\b",
            r"\b(but|yet|however|instead)\b",
            r"\b(then|until|finally)\b",
            r"\byou see\b",
            r"\?",
        ]
        hits += np.array(
            [
                bool(re.search(regex, s, re.I))
                for regex, s in zip(
                    flags, [sentences[0], sentences[0], mid, mid, text, sentences[-1]]
                )
            ]
        )

    def summary(series):
        return [
            float(x)
            for x in (
                np.mean(series),
                np.median(series),
                *np.percentile(series, [25, 75]),
            )
        ]

    return dict(
        near=near_count,
        later=later_starts,
        no_cut=no_cut,
        broad=sum(spikes),
        soft=sum(soft),
        hard=sum(hard),
        stats={k: summary(v) for k, v in values.items() if v},
        n=len(files),
        total=sum(values["duration"]),
        cuts=sum(values["cuts"]),
        strict=sum(values["strict"]),
        frames=frames,
        bins=bins.tolist(),
        shot=summary(all_lengths),
        gap=summary(internal) if internal else None,
        hits=hits.tolist(),
        narrated=len(values["words"]),
        indexed=indexed,
        threshold=threshold,
        pause=pause,
    )


def render(out, title, files, threshold, pause, sample, review):
    """Draw a single journal using aggregate measurements and distributions only."""
    from analyze import DARK, GRAY, TEAL, PAPER, PALE, GOLD, INK

    data = pool(files, threshold, pause)
    colors = palette(files)
    stats = data["stats"]
    n = data["n"]
    pages = 3 + bool(sample) + bool(review)
    parts = analyze.layout(out, title, pages)
    pdf, page, text, rect, table = parts

    def metrics(y, items):
        rows = []
        for label, series, unit in items:
            mean, med, q1, q3 = series
            rows.append(
                [
                    label,
                    f"{mean:.2f}{unit}",
                    f"{med:.2f}{unit}",
                    f"{q1:.2f} - {q3:.2f}{unit}",
                ]
            )
        table(
            y,
            ["MEASURE", "AVERAGE", "MEDIAN", "MIDDLE 50%"],
            rows,
            [180, 100, 100, 148],
            26,
        )

    def callout(title, line1, line2):
        rect(42, 645, 528, 87, DARK, 4)
        text(56, 666, title, 9, GOLD, True)
        text(56, 689, line1, 11, PAPER, width=496)
        text(56, 709, line2, 11, PAPER, width=496)

    def bars(y, labels, values, maximum):
        for i, (label, value) in enumerate(zip(labels, values)):
            top = y + 23 * i
            text(42, top + 10, label, 10, INK)
            rect(220, top, 275, 11, PALE)
            rect(220, top, 275 * value / maximum, 11, TEAL)
            text(568, top + 10, f"{100*value/maximum:.1f}%", 10, TEAL, True, right=True)

    page("Editing rhythm", "01  /  COLLECTION SUMMARY", "CUTS & DURATION")
    text(
        42,
        135,
        f"{n} videos   /   {data['total']/60:.1f} minutes   /   {data['frames']:,} frames   /   {data['cuts']:,} estimated cuts",
        12,
        GRAY,
    )
    rect(42, 157, 528, 75, DARK, 4)
    for i, (label, num) in enumerate(
        [
            ("CUTS PER VIDEO", stats["cuts"][0]),
            ("CUTS PER MINUTE", stats["rate"][0]),
            ("SECONDS PER SHOT", data["shot"][0]),
        ]
    ):
        text(58 + i * 174, 181, label, 9, GOLD, True)
        text(58 + i * 174, 214, f"{num:.2f}", 22, PAPER, True)
    metrics(
        251,
        [
            ("Duration per video", stats["duration"], "s"),
            ("Cuts per video", stats["cuts"], ""),
            ("Cuts per minute", stats["rate"], ""),
            ("Shot length", data["shot"], "s"),
        ],
    )
    text(
        42,
        400,
        "Each video contributes equally to the first three rows. Shot length pools all estimated shots.",
        10,
        GRAY,
    )
    text(42, 437, "SHOT LENGTH DISTRIBUTION   /   SHARE OF ALL SHOTS", 9, TEAL, True)
    bars(
        454,
        [
            "Under 1 second",
            "1 to under 2 seconds",
            "2 to under 4 seconds",
            "4 to under 8 seconds",
            "8 seconds or longer",
        ],
        data["bins"],
        sum(data["bins"]),
    )
    signal = "grayscale" if data["indexed"] else "RGB"
    text(
        42,
        588,
        f"A cut requires {threshold:g}% average {signal} change and a spike of 2.5 times the nearby mean.",
        10,
    )
    text(
        42,
        606,
        "The baseline uses up to four frames on each side. Detections within 0.20 seconds merge.",
        10,
    )
    text(
        42,
        624,
        f"{data['no_cut']} of {n} videos had no detected cuts. Fast moves can trigger cuts. Dissolves can be missed.",
        10,
        GRAY,
    )
    callout(
        "SENSITIVITY CHECK",
        f"At 2x the nearby mean, the average is {data['soft']/n:.2f} cuts per video. At 3x it is {data['hard']/n:.2f}.",
        (
            f"The imported motion and histogram detector estimates {data['strict']/n:.2f} cuts per video."
            if data["indexed"]
            else f"Without the spike test the threshold flags {data['broad']/n:.2f} changes per video, including motion."
        ),
    )
    pdf.showPage()

    page("Color across the collection", "02  /  PICTURE", "PALETTE & LIGHT")
    order = np.argsort(-np.array(colors["shares"]))
    text(
        42,
        137,
        f"{colors['samples']:,} sampled frames at 2 fps. Each video has the same weight in the average.",
        11,
        GRAY,
    )
    x = 42
    for i in order:
        width = 528 * colors["shares"][i] / 100
        if width:
            rect(x, 156, width, 36, colors["colors"][i])
        x += width
    text(42, 216, "COLOR FAMILY   /   MEAN PIXEL SHARE", 9, TEAL, True)
    for j, i in enumerate(order):
        y = 231 + j * 19
        share = colors["shares"][i]
        if share:
            rect(42, y, 22, 13, colors["colors"][i])
        text(76, y + 10, FAMILIES[i], 10, INK, True)
        text(153, y + 10, colors["colors"][i] if share else "-", 9, GRAY)
        rect(220, y + 2, 275, 9, PALE)
        if share:
            rect(220, y + 2, 275 * share / 100, 9, TEAL)
        text(566, y + 10, f"{share:.2f}%", 10, INK, True, right=True)
    text(
        42,
        460,
        "Swatches are the mean RGB values within each family. On-screen text and borders are included.",
        10,
        GRAY,
    )
    metrics(
        482,
        [
            ("Brightness", stats["brightness"], "%"),
            ("HSV saturation", stats["saturation"], "%"),
            ("Contrast", stats["contrast"], "%"),
        ],
    )
    text(
        42,
        609,
        (
            "Contrast uses the gap between the 95th and 5th brightness percentiles."
            if data["indexed"]
            else "Contrast is the standard deviation of brightness as a share of full scale."
        ),
        10,
        GRAY,
    )
    callout(
        "HOW COLORS ARE GROUPED",
        "Pixels below 15% value count as black. Below 15% saturation, pixels count as gray or white.",
        "White starts at 85% value. Remaining pixels are grouped by hue after 5-bit RGB quantization.",
    )
    pdf.showPage()

    page("Narration pacing", "03  /  SPEECH", "RHYTHM & PAUSES")
    m = data["narrated"]
    text(
        42,
        137,
        f"{m} of {n} videos have usable word timestamps. Rates include pauses.",
        12,
        GRAY,
    )
    if m:
        metrics(
            161,
            [
                ("Words per video", stats["words"], ""),
                ("Words per minute", stats["speed"], ""),
                ("Phrases per video", stats["phrases"], ""),
                ("Words per phrase", stats["length"], ""),
            ],
        )
        text(
            42,
            313,
            f"A pause of {pause:g} seconds or longer starts a new phrase. Each video has equal weight.",
            10,
            GRAY,
        )
        if data["gap"]:
            text(
                42,
                341,
                f"Across internal pauses, the mean gap is {data['gap'][0]:.2f}s and the median is {data['gap'][1]:.2f}s.",
                11,
            )
            text(
                42,
                362,
                f"{data['near']} of {data['later']} later phrase starts occur within 0.30 seconds of a detected cut.",
                11,
            )
        else:
            text(42, 346, "No internal gap met the pause threshold.", 11)
        text(
            42,
            401,
            "ENGLISH WORDING CUES   /   SHARE OF TIMED TRANSCRIPTS",
            9,
            TEAL,
            True,
        )
        bars(
            421,
            [
                "Third-person opening cue",
                "You or your in opening",
                "Contrast in middle",
                "Sequence in middle",
                "You see anywhere",
                "Ends in a question",
            ],
            data["hits"],
            m,
        )
        text(
            42,
            581,
            "A cue counts once per transcript. Categories can overlap. Punctuation affects sentence boundaries.",
            10,
            GRAY,
        )
        text(
            42,
            601,
            "Contrast checks but, yet, however or instead. Sequence checks then, until or finally.",
            10,
            GRAY,
        )
    else:
        text(
            42,
            195,
            "Speech timing cannot be measured from these sources. No rates have been inferred.",
            11,
        )
    callout(
        "COVERAGE",
        f"{len(sample[1]) if sample else 0} distinct transcript records qualify for English language patterns.",
        "Phrase boundaries measure pauses. They do not establish shifts in meaning or changes of speaker.",
    )
    pdf.showPage()
    if sample:
        analyze.pattern_pages(sample, review, parts, 4)
    pdf.save()
