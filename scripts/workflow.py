"""Shared inbox, acquisition and speech preparation for both root commands."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import reflib
import refs

ROOT = Path(__file__).resolve().parents[1]
VIDEO = {".mp4", ".webm", ".avi", ".mkv", ".mov", ".m4v", ".ts", ".mpeg", ".mpg"}
AUDIO = {".mp3", ".wav", ".ogg", ".opus", ".flac", ".aac", ".m4a"}
URL = re.compile(r"https?://\S+$", re.I)


def key(path):
    if path.parent.parent == ROOT / "media" and path.name.startswith("video."):
        return path.parent.name
    return path.stem + "-" + hashlib.sha256(str(path).encode()).hexdigest()[:10]


def entries(raw):
    active = False
    for index, line in enumerate(raw.decode("utf-8").splitlines(keepends=True)):
        value = line.strip()
        if value.startswith("## "):
            active = value == "## Intake"
        if active and value and not value.startswith(("#", "<!--")):
            yield index, value.split(" — ", 1)[0].strip().strip('"')


def finish(root, original, done):
    if not done:
        return
    inbox, library = root / "INBOX.md", root / "LIBRARY.md"
    with reflib.Lock(root):
        if inbox.read_bytes() != original:
            raise RuntimeError(
                "Inbox changed during processing. Outputs saved, queue untouched."
            )
        lines = original.decode().splitlines(keepends=True)
        urls = [
            lines[i].rstrip("\r\n")
            for i, source in entries(original)
            if i in done and URL.fullmatch(source)
        ]
        if urls:
            previous = (
                library.read_bytes()
                if library.exists()
                else b"# Library\n\n## Processed\n\n"
            )
            existing = set(previous.decode().splitlines())
            new = [line for line in dict.fromkeys(urls) if line not in existing]
            if new:
                newline = b"\r\n" if b"\r\n" in previous else b"\n"
                tmp = root / ".locks" / "library.tmp"
                tmp.write_bytes(
                    previous
                    + (b"" if previous.endswith(b"\n") else newline)
                    + newline.join(s.encode() for s in new)
                    + newline
                )
                os.replace(tmp, library)
        tmp = root / ".locks" / "inbox.tmp"
        tmp.write_bytes(
            "".join(s for i, s in enumerate(lines) if i not in done).encode()
        )
        os.replace(tmp, inbox)


def local_files(root, source, analysis):
    if os.name != "nt" and re.match(r"^[A-Za-z]:[\\/]", source):
        source = "/mnt/" + source[0].lower() + "/" + source[3:].replace("\\", "/")
    path = (root / source).resolve()
    allowed = VIDEO if analysis else VIDEO | AUDIO
    files = [path] if path.is_file() else sorted(path.rglob("*"))
    result = {p.resolve() for p in files if p.is_file() and p.suffix.lower() in allowed}
    if not result:
        raise ValueError("No supported local files")
    return result


def acquire(root, url, download, analysis):
    def run(*args):
        subprocess.run(
            [sys.executable, str(root / "scripts/refs.py"), "--root", str(root), *args],
            check=True,
        )

    lib = reflib.Library(root)
    ref = lib.find(url)
    if not ref and not download:
        raise ValueError("Unknown URL. Use --allow-download for authorized sources.")
    if not ref or any(
        url not in ref.get(k, []) for k in ("intake_urls", "source_urls")
    ):
        run("intake", "--url", url, *(["--fetch-metadata"] if not ref else []))
        lib = reflib.Library(root)
        ref = lib.get(url)
    cached = root / "research" / ref["id"] / "speech.json"
    if not analysis and cached.is_file():
        video = lib.asset(ref, "video")
        saved = json.loads(cached.read_text(encoding="utf-8"))
        if (
            video
            and saved.get("source_sha256") == video["sha256"]
            and saved["data"].get("text", "").strip()
        ):
            export_text(cached.parent, saved["data"]["text"])
            return None
    if not analysis:
        for role in ("transcript", "audio"):
            asset = lib.asset(ref, role)
            if asset and refs.asset_integrity(root, asset)[0] != "missing":
                run("sync", ref["id"], "--narration")
                if (
                    not (root / "research" / ref["id"] / "narration.txt")
                    .read_text(encoding="utf-8")
                    .strip()
                ):
                    raise ValueError("No spoken text available")
                return None
    video = lib.asset(ref, "video")
    state = refs.asset_integrity(root, video)[0] if video else "missing"
    if state == "missing" and download:
        run("sync", ref["id"], "--allow-download")
        lib = reflib.Library(root)
        ref = lib.get(url)
        video = lib.asset(ref, "video")
    if not video or refs.asset_integrity(root, video)[0] != "present-verified":
        raise ValueError("Missing or unverified catalog video")
    return lib.asset_path(ref, "video").resolve()


def captions(value):
    words = []

    def seconds(s):
        return sum(
            float(part) * 60**i
            for i, part in enumerate(reversed(s.replace(",", ".").split(":")))
        )

    for cue in re.split(r"\n\s*\n", value.replace("\r", "")):
        m = re.search(r"([\d:.,]+)\s+-->\s+([\d:.,]+).*?\n(.+)", cue, re.S)
        if m:
            text = re.sub("<[^>]*>", "", m[3]).strip()
            if text:
                words.append(dict(start=seconds(m[1]), end=seconds(m[2]), text=text))
    # Subtitle cues are not word timestamps. Keep them separate.
    return dict(text="\n".join(w["text"] for w in words), cues=words)


def speech(path, analysis):
    """Prefer existing text and embedded captions. Cache new local results by content."""
    import analyze

    data = analyze.transcript(path)
    if data.get("text") or data.get("words"):
        return data
    for ext in (".srt", ".vtt"):
        side = path.with_suffix(ext)
        if side.is_file():
            data = captions(side.read_text(encoding="utf-8-sig"))
            if data["text"]:
                return data
    streams = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ]
        )
    )["streams"]
    for stream in streams:
        if stream["codec_type"] == "subtitle" and stream["codec_name"] in (
            "subrip",
            "webvtt",
            "mov_text",
            "ass",
            "ssa",
        ):
            result = subprocess.run(
                analyze.ff(path, "-map", f"0:{stream['index']}", "-f", "srt", "-"),
                capture_output=True,
                text=True,
            )
            data = captions(result.stdout)
            if result.returncode == 0 and data["text"]:
                return data
    if not any(s["codec_type"] == "audio" for s in streams):
        if analysis:
            return {}
        raise ValueError("No captions or audio")
    with tempfile.TemporaryDirectory(dir=ROOT / ".locks") as temp:
        wav = Path(temp) / "speech.wav"
        subprocess.run(
            analyze.ff(path, "-map", "0:a:0", "-ac", "1", "-ar", "16000", str(wav)),
            check=True,
        )
        from pywhispercpp.model import Model

        model = Model(
            refs.WHISPER_MODEL,
            n_threads=min(8, os.cpu_count() or 4),
            redirect_whispercpp_logs_to=None,
        )
        words = [
            dict(start=s.t0 / 100, end=s.t1 / 100, text=s.text.strip())
            for s in model.transcribe(
                str(wav),
                token_timestamps=True,
                max_len=1,
                split_on_word=True,
                print_progress=False,
            )
            if s.text.strip()
        ]
        return dict(
            text=" ".join(w["text"] for w in words),
            words=words,
            model=refs.WHISPER_MODEL,
        )


def prepare(path, analysis):
    import analyze

    target = ROOT / "research" / key(path)
    data = speech(path, analysis)
    text = data.get("text") or " ".join(w["text"] for w in data.get("words", []))
    if not text.strip() and not analysis:
        raise ValueError("No speech or captions found")
    if data and not analyze.transcript(path):
        reflib.write_json_atomic(
            target / "speech.json",
            dict(source_sha256=reflib.sha256_file(path), data=data),
        )
    if not analysis:
        target.mkdir(parents=True, exist_ok=True)
        export_text(target, text)


def export_text(target, text):
    out = target / "narration.txt"
    tmp = ROOT / ".locks" / "narration.tmp"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, out)
    print(out)


def process(root, analysis, download, render=None, lines=None):
    """A directory line succeeds only if all its supported children succeed."""
    original = (root / "INBOX.md").read_bytes()
    pending = dict(entries(original))
    if lines:
        indices = {n - 1 for n in lines}
        if not indices <= pending.keys():
            raise ValueError(
                "Every --line must identify a source in the Intake section"
            )
        pending = {i: source for i, source in pending.items() if i in indices}
    if not pending:
        print("Inbox is empty.")
        return 0
    jobs = {}
    ready = set()
    for i, source in pending.items():
        try:
            if URL.fullmatch(source):
                path = acquire(root, source, download, analysis)
                jobs[i] = {path} if path else set()
            else:
                jobs[i] = local_files(root, source, analysis)
        except Exception as error:
            print(f"Line {i+1}: {error}", file=sys.stderr)
    for path in sorted(set().union(*jobs.values())):
        try:
            prepare(path, analysis)
            ready.add(path)
        except Exception as error:
            print(f"{path}: {error}", file=sys.stderr)
    if analysis:
        if len(jobs) != len(pending) or any(
            not files or not files <= ready for files in jobs.values()
        ):
            print(
                "Incomplete batch. No report published. Inbox retained.",
                file=sys.stderr,
            )
            return 1
        ready = render(sorted(ready))
    done = {i for i, files in jobs.items() if files <= ready}
    finish(root, original, done)
    print(f"{len(done)} completed, {len(pending)-len(done)} pending")
    return int(len(done) != len(pending))


def collection_files(root, name):
    """Read existing library assets only. Never queue, fetch or transcribe here."""
    library = reflib.Library(root)
    records = [
        r for r in library.catalog["references"] if name in r.get("collections", [])
    ]
    if not records:
        raise ValueError(f"Unknown or empty collection: {name}")
    files = []
    for record in records:
        roles = (
            ("video",)
            if record.get("speech_status") == "unusable"
            else ("video", "transcript")
        )
        for role in roles:
            asset = library.asset(record, role)
            if not asset or refs.asset_integrity(root, asset)[0] != "present-verified":
                raise ValueError(f"{record['id']}: missing or invalid {role}")
        if len(roles) == 1:
            files.append(library.asset_path(record, "video"))
            continue
        transcript = reflib.read_transcript(library.asset_path(record, "transcript"))
        words = transcript.get("words")
        if not isinstance(words, list) or not words:
            raise ValueError(f"{record['id']}: missing timed words")
        previous = 0
        for word in words:
            start, end = float(word["start"]), float(word["end"])
            if not isinstance(
                word["text"], str
            ) or not previous <= start <= end < float("inf"):
                raise ValueError(f"{record['id']}: invalid word fields")
            previous = start
        files.append(library.asset_path(record, "video"))
    return files


def main(analysis):
    parser = argparse.ArgumentParser(
        description="Process INBOX.md and archive successful links."
    )
    parser.add_argument(
        "--line",
        type=int,
        action="append",
        help="Only process this 1-based inbox line. Repeat to select more.",
    )
    parser.add_argument(
        "--allow-download",
        action="store_true",
        help="Allow public URL metadata and missing media acquisition",
    )
    if analysis:
        parser.add_argument(
            "--collection", help="Use an imported collection instead of the inbox"
        )
        parser.add_argument(
            "--check",
            action="store_true",
            help="Verify collection inputs only, without generating reports",
        )
        parser.add_argument(
            "--codex-fallback",
            action="store_true",
            help="Allow Codex only for unresolved script stages",
        )
        parser.add_argument(
            "--require-formula",
            action="store_true",
            help="Keep queue pending if script structure cannot be supported",
        )
        parser.add_argument(
            "--grouped",
            action="store_true",
            help="Compare preclassified categories and formats with camera motion",
        )
        parser.add_argument("--threshold", type=float, default=12)
        parser.add_argument("--pause", type=float, default=0.35)
    args = parser.parse_args()
    render = None
    if analysis:
        import analyze

        if not (0 < args.threshold <= 100 and 0 < args.pause < float("inf")):
            parser.error("Invalid threshold or pause")

        if args.grouped and (
            not args.collection or args.codex_fallback or args.require_formula
        ):
            parser.error(
                "--grouped requires a classified collection and uses local cue counts"
            )
        if args.check and not args.collection:
            parser.error("--check requires --collection")
        if args.collection and (args.line or args.allow_download):
            parser.error(
                "Collections use local assets only. Omit --line and --allow-download."
            )

        def render(files):
            return analyze.generate(
                files,
                args.threshold,
                args.pause,
                codex=args.codex_fallback,
                required=args.require_formula,
                collection=args.collection,
            )

        if args.collection:
            try:
                files = collection_files(ROOT, args.collection)
            except (ValueError, reflib.LibraryError) as error:
                parser.error(str(error))
            print(f"{args.collection}: {len(files)} verified videos")
            if args.check:
                return 0
            if args.grouped:
                if args.collection == "ridiculous-story":
                    import choreography

                    choreography.generate(args.collection, args.pause)
                    return 0
                import grouped

                grouped.generate(args.collection, args.threshold, args.pause)
                return 0
            return int(len(render(files)) != len(files))

    with reflib.Lock(ROOT, name="inbox-run"):
        return process(ROOT, analysis, args.allow_download, render, args.line)
