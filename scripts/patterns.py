"""Transcript-only statistics and source-bound editorial review."""

import hashlib
import json
import re
from statistics import median

TOKEN = re.compile(r"\b[\w]+(?:['’]\w+)*\b")
RULES = [
    ("Short opening", "First sentence has 10 words or fewer"),
    ("Direct address", "You or your in the first two sentences"),
    ("Question", "At least one question mark"),
    ("Contrast", "A sentence starts with but, yet or however"),
    ("Explanation cue", "Because, here's why, you see or that's why"),
    ("Brief ending", "Last sentence has 8 words or fewer"),
]


def profile(data):
    value = data.get("text") or " ".join(w["text"] for w in data.get("words", []))
    value = value.lower().replace("’", "'").strip()
    if data.get("language", "en") not in ("en", "english") or not TOKEN.search(value):
        return None
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", value) if TOKEN.search(s)]
    lengths = [len(TOKEN.findall(s)) for s in sentences]
    segmented = len(sentences) > 1
    flags = [
        lengths[0] <= 10 if segmented else None,
        (
            bool(re.search(r"\b(?:you|your)\b", " ".join(sentences[:2])))
            if segmented
            else None
        ),
        "?" in value,
        any(re.match(r"(but|yet|however)\b", s) for s in sentences),
        bool(re.search(r"\b(because|here's why|you see|that's why)\b", value)),
        lengths[-1] <= 8 if segmented else None,
    ]
    return flags, lengths if segmented else []


def collect(files, load, documents=None):
    records = {}
    for path in files:
        data = load(path)
        result = profile(data)
        if result:
            key = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            records[key] = result
            if documents is not None:
                documents[key] = data.get("text") or " ".join(
                    w["text"] for w in data["words"]
                )
    if not records:
        return None
    fingerprint = hashlib.sha256("".join(sorted(records)).encode()).hexdigest()
    return fingerprint, list(records.values())


def review_for(root, fingerprint, count):
    path = root / "research" / "reviews" / (fingerprint + ".json")
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))["patterns"]
    return validate(rows, count)


def validate(rows, count):
    if not 1 <= len(rows) <= 5:
        raise ValueError("Expected 1-5 reviewed patterns")
    for row in rows:
        if type(row["count"]) is not int or not 0 <= row["count"] <= count:
            raise ValueError("Review count outside sample")
        for key, limit in [("label", 40), ("finding", 98), ("exception", 98)]:
            if not isinstance(row[key], str) or not 1 <= len(row[key]) <= limit:
                raise ValueError("Invalid review field: " + key)
    return rows


def draw(records, review, page, text, rect, table, pdf, section, colors):
    teal, dark, paper, gray, pale = colors
    n = len(records)
    page("Narration patterns", f"{section:02d}  /  LANGUAGE", "LOCAL COUNTS")
    text(
        42,
        136,
        f"Sample of {n} distinct transcript record{'s' if n!=1 else ''}. Each cue counts at most once per recording.",
        12,
        gray,
    )
    text(
        42,
        157,
        "Counts describe wording. They cannot establish the purpose of a question or the tone of an ending.",
        11,
        gray,
    )
    rows = []
    for i, (label, description) in enumerate(RULES):
        values = [flags[i] for flags, _ in records if flags[i] is not None]
        rows.append(
            [label, description, f"{sum(values)} / {len(values)}" if values else "N/A"]
        )
    table(185, ["CUE", "DETECTION RULE", "MATCHES"], rows, [121, 330, 77], 30)
    text(42, 430, "SENTENCE LENGTH   /   MEDIAN WORD COUNT", 9, teal, True)
    lengths = [ls for _, ls in records if ls]
    if lengths:
        stats = [
            median(ls[0] for ls in lengths),
            median(v for ls in lengths for v in ls),
            median(ls[-1] for ls in lengths),
        ]
        for i, (name, value) in enumerate(
            zip(["Opening", "All sentences", "Closing"], stats)
        ):
            y = 458 + i * 33
            text(42, y + 10, name, 10, teal, True)
            rect(150, y, 360, 12, pale)
            rect(150, y, 360 * value / max(stats), 12, teal)
            text(530, y + 10, f"{value:g}", 10, teal, True)
    else:
        text(
            42,
            460,
            "Not enough sentence boundaries to estimate opening and closing lengths.",
            11,
            gray,
        )
    text(42, 573, "HOW TO READ THE SAMPLE", 9, teal, True)
    text(
        42,
        597,
        "The first and last sentences each contribute one observation per segmented transcript.",
        11,
    )
    text(
        42,
        615,
        "The middle bar pools all sentences. Missing punctuation can merge phrases or hide questions.",
        11,
    )
    rect(42, 649, 528, 79, dark, 4)
    text(56, 676, "SCOPE", 9, paper, True)
    text(
        56,
        698,
        "English rules apply to English or untagged transcripts. Missing transcripts are excluded.",
        10,
        paper,
    )
    text(
        56,
        715,
        "One recording describes a single example. Recurrence requires several independent examples.",
        10,
        paper,
    )
    pdf.showPage()
    if not review:
        return
    page(
        "How the scripts work",
        f"{section+1:02d}  /  EDITORIAL REVIEW",
        "SCRIPT STRUCTURE",
    )
    text(
        42,
        137,
        f"Reading of {n} transcript{'s' if n!=1 else ''}. Counts show how often each cue occurs in its position.",
        12,
        gray,
    )
    for i, row in enumerate(review):
        y = 174 + i * 101
        rect(42, y, 528, 85, pale, 4)
        text(56, y + 22, row["label"], 13, teal, True, width=410)
        text(552, y + 22, f"{row['count']} / {n}", 12, teal, True, right=True)
        text(56, y + 45, row["finding"], 11, width=497)
        text(56, y + 65, row["exception"], 10, gray, width=497)
    text(
        42,
        710,
        "Stage counts overlap. Only the sequence count measures the full pattern in the same script.",
        10,
        gray,
    )
    pdf.showPage()
