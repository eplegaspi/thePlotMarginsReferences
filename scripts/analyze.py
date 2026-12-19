"""Offline, deterministic video measurements and illustrated PDF reports."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import reflib
import patterns
import workflow

ROOT = Path(__file__).resolve().parents[1]
EXT = {".mp4", ".webm", ".avi", ".mkv", ".mov", ".m4v", ".ts", ".mpeg", ".mpg"}
INK, TEAL, RED, GRAY, PALE = "#17383A", "#176D68", "#A66A1F", "#586D6A", "#E6E6D8"
PAPER, DARK, GOLD, RULE = "#F8F4E8", "#123A3D", "#E5B44E", "#C9D1C2"


def ff(path, *args):
    return [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(path),
        *args,
    ]


def color_metrics(rgb, hist):
    hist += np.bincount((rgb.astype(int) // 32) @ [64, 8, 1], minlength=512)
    y = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    high = rgb.max(1)
    sat = ((high - rgb.min(1)) / np.maximum(high, 1)).mean() * 100
    return y.mean() * 100 / 255, y.std() * 100 / 255, sat


def detect_cuts(times, change, threshold):
    cuts = []
    for i in np.flatnonzero(change >= threshold):
        if not cuts or times[i] - cuts[-1] >= 0.2:
            cuts.append(float(times[i]))
    return cuts


def measure(path, threshold):
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    audio = next((s for s in probe["streams"] if s["codec_type"] == "audio"), None)
    pts = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-select_streams",
            "v:0",
            "-show_entries",
            "frame=best_effort_timestamp_time",
            "-of",
            "csv=p=0",
            str(path),
        ],
        text=True,
    )
    times = np.array(
        [float(t.split(",")[0]) for t in pts.splitlines() if t.split(",")[0]]
    )
    times -= times[0]
    duration = float(video.get("duration") or probe["format"]["duration"])
    if duration <= times[-1]:
        duration = times[-1] + (np.median(np.diff(times)) if len(times) > 1 else 0.04)
    rows, previous = [], None
    hist = np.zeros(512, dtype=np.int64)
    with subprocess.Popen(
        ff(
            path,
            "-map",
            "0:v:0",
            "-vf",
            "scale=96:54:flags=area",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ),
        stdout=subprocess.PIPE,
    ) as proc:
        while raw := proc.stdout.read(96 * 54 * 3):
            rgb = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.float32)
            brightness, contrast, sat = color_metrics(rgb, hist)
            change = (
                0 if previous is None else np.abs(rgb - previous).mean() * 100 / 255
            )
            rows.append([change, brightness, contrast, sat])
            previous = rgb
    if proc.returncode or len(times) != len(rows):
        raise ValueError("Frame decode or timestamp mismatch")
    data = np.array(rows).T
    cuts = detect_cuts(times, data[0], threshold)
    levels, peak = [], 0
    if audio:
        with subprocess.Popen(
            ff(path, "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"),
            stdout=subprocess.PIPE,
        ) as proc:
            while raw := proc.stdout.read(6400):
                samples = np.frombuffer(raw, "<f4")
                peak = max(peak, float(np.max(abs(samples))))
                levels.append(20 * np.log10(max(1e-5, np.sqrt(np.mean(samples**2)))))
        if proc.returncode:
            raise ValueError("Audio decode failed")
    return video, audio, duration, times, data, cuts, hist, np.array(levels), peak


def group_beats(words, pause):
    """Group timestamped tokens into (start, end, count) runs."""
    groups = []
    for word in words:
        if not word["text"].strip():
            continue
        start, end = float(word["start"]), float(word["end"])
        if not (0 <= start <= end and np.isfinite(end)):
            raise ValueError("Invalid transcript timing")
        if groups and start < groups[-1][0]:
            raise ValueError("Unordered word timestamps")
        if not groups or round(start - groups[-1][1], 6) >= pause:
            groups.append([start, end, 1])
        else:
            groups[-1][1] = max(groups[-1][1], end)
            groups[-1][2] += 1
    return groups


def transcript(path):
    source = path.with_suffix(".json")
    if path.is_relative_to(ROOT / "media") and path.name.startswith("video."):
        library = reflib.Library(ROOT)
        record=library.get(path.parent.name)
        if record.get("speech_status")=="unusable":
            return {}
        asset = library.asset(record, "transcript")
        source = ROOT / asset["path"] if asset else None
        if source and source.exists() and reflib.sha256_file(source) != asset["sha256"]:
            raise ValueError("Transcript failed integrity verification")
    if source and source.is_file():
        data = reflib.read_transcript(source)
        if data.get("words") or data.get("text"):
            return data
    cache = ROOT / "research" / workflow.key(path) / "speech.json"
    if cache.is_file():
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved["source_sha256"] == reflib.sha256_file(path):
            return saved["data"]
    return {}


def read_words(path, duration):
    words = transcript(path).get("words", [])
    return [w for w in words if float(w["start"]) < duration and w["text"].strip()]


def layout(dest, footer, pages):
    pdf = Canvas(str(dest), pagesize=(612, 792), invariant=True)
    pdf.setTitle(footer)
    serif = "Times-Bold"
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")
    if font.exists():
        pdfmetrics.registerFont(TTFont("Journal", str(font)))
        serif = "Journal"

    def text(
        x, y, s, size=10, color=INK, bold=False, face=None, right=False, width=None
    ):
        face = face or ("Helvetica-Bold" if bold else "Helvetica")
        s = str(s)
        width = width or (x - 42 if right else 570 - x)
        size = min(size, size * width / max(pdfmetrics.stringWidth(s, face, size), 1))
        pdf.setFillColor(HexColor(color))
        pdf.setFont(face, size)
        (pdf.drawRightString if right else pdf.drawString)(x, 792 - y, s)

    def rect(x, y, w, h, c, r=0):
        pdf.setFillColor(HexColor(c))
        pdf.roundRect(x, 792 - y - h, w, h, r, fill=1, stroke=0)

    def page(title, section, topic):
        rect(0, 0, 612, 792, PAPER)
        text(42, 36, "VIDEO RESEARCH  /  FIELD JOURNAL", 9, TEAL, True)
        text(570, 36, topic, 9, GRAY, True, right=True)
        rect(42, 44, 528, 0.8, RULE)
        text(42, 72, section, 9, TEAL, True)
        text(42, 108, title, 30, face=serif)
        rect(42, 753, 528, 0.8, RULE)
        text(42, 772, footer, 8, GRAY, True, width=438)
        text(
            570,
            772,
            f"{pdf.getPageNumber():02d}  /  {pages:02d}",
            8,
            GRAY,
            True,
            right=True,
        )

    def table(y, labels, rows, widths, h=26):
        rect(42, y, 528, h, DARK)
        for i, row in enumerate([labels, *rows]):
            top = y + i * h
            if i:
                if i % 2:
                    rect(42, top, 528, h, "#EFEDDF")
                rect(42, top + h, 528, 0.5, RULE)
            x = 42
            for k, (word, w) in enumerate(zip(row, widths)):
                text(
                    x + 10,
                    top + h * 0.65,
                    word,
                    10 if i else 9,
                    INK if i else PAPER,
                    k == 0 or not i,
                    width=w - 15,
                )
                x += w

    return pdf, page, text, rect, table


def pattern_pages(sample, review, layout_parts, section):
    pdf, page, text, rect, table = layout_parts
    patterns.draw(
        sample[1],
        review,
        page,
        text,
        rect,
        table,
        pdf,
        section,
        (TEAL, DARK, PAPER, GRAY, PALE),
    )


def sources(args):
    files = set()
    for arg in args:
        p = (ROOT / arg).resolve()
        if not p.exists():
            raise FileNotFoundError(p)
        for f in p.rglob("*") if p.is_dir() else [p]:
            if f.is_file() and f.suffix.lower() in EXT:
                files.add(f.resolve())
    return sorted(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--threshold", type=float, default=12)
    parser.add_argument(
        "--pause",
        type=float,
        default=0.35,
        help="minimum gap between beats, in seconds",
    )
    parser.add_argument(
        "--patterns-only",
        action="store_true",
        help="Compare transcripts without decoding videos",
    )
    args = parser.parse_args()
    if not 0 < args.pause < np.inf:
        parser.error("pause must be positive")
    if not 0 < args.threshold <= 100:
        parser.error("threshold must be in (0,100]")
    files = sources(args.paths)
    if not files:
        parser.error("Supply paths or run analysis.py for INBOX.md.")
    completed = generate(files, args.threshold, args.pause, args.patterns_only)
    raise SystemExit(int(len(completed) != len(files)))


def generate(
    files,
    threshold,
    pause,
    patterns_only=False,
    codex=False,
    required=False,
    collection=None,
):
    """Publish one atomic report for the entire selection, never one per source."""
    import collection_report
    from script_review import formula

    files = sorted(set(files))
    if not files:
        raise ValueError("No videos selected")
    documents = {}
    sample = patterns.collect(files, transcript, documents)
    if required and len(documents) != len(files):
        raise ValueError(
            "A distinct, usable transcript is required for every selected video"
        )
    review = formula(ROOT, documents.values(), codex, required)
    if patterns_only and not sample:
        raise ValueError("No usable English or untagged transcripts")
    if collection and (
        Path(collection).name != collection or collection in (".", "..")
    ):
        raise ValueError("Invalid collection name")
    key = (
        collection
        or "batch-"
        + hashlib.sha256(json.dumps([str(p) for p in files]).encode()).hexdigest()[:16]
    )
    dest = (
        ROOT
        / "research"
        / "collections"
        / key
        / ("patterns.pdf" if patterns_only else "analysis.pdf")
    )
    with reflib.Lock(
        ROOT, name="report-" + hashlib.sha256(str(dest).encode()).hexdigest()
    ):
        with tempfile.TemporaryDirectory(dir=ROOT / ".locks") as tmp:
            out = Path(tmp) / dest.name
            title = f"{key}   /   {len(files)} videos"
            if patterns_only:
                parts = layout(out, title, 1 + bool(review))
                pattern_pages(sample, review, parts, 1)
                parts[0].save()
            else:
                collection_report.render(
                    out, title, files, threshold, pause, sample, review
                )
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(out, dest)
    print(dest)
    return set(files)


if __name__ == "__main__":
    main()
