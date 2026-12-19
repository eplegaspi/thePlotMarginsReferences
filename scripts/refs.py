"""Central reference library CLI. Run from anywhere; the root is this repository unless --root or
$VIDEO_RESEARCH_ROOT says otherwise.

  intake   [--fetch-metadata]          INBOX.md -> catalog (offline by default: lists unknown URLs)
  lookup   <id|url> [--path ROLE]      catalog record with live availability, or one absolute asset path
  status   [id ...]                    which assets are present locally
  sync     [id ...] [steps]            create missing local artifacts; skips verified ones
  verify   [id ...] [--strict]         size + sha256 of every local asset against the catalog
  rollback --manifest M [--apply]      copy verified central files back to missing original paths

Read-only commands (lookup, status, verify) never download or write. Only `sync --allow-download` downloads.
"""
import argparse
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reflib  # noqa: E402

# Keep preprocessing compatible with imported assets.
WHISPER_MODEL = "large-v3-turbo-q5_0"
VIDEO_FORMAT = "bv*+ba/b"


def die(msg, code=2):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def rel_to_path(root, rel):
    return root / Path(*rel.split("/"))


def find_ytdlp(root):
    for p in (root / ".venv" / "bin" / "yt-dlp", root / ".venv" / "Scripts" / "yt-dlp.exe"):
        if p.exists():
            return str(p)
    found = shutil.which("yt-dlp")
    if not found:
        die(f"yt-dlp not found. Install it in {root / '.venv'} (see README) or on PATH.")
    return found


def tree_hash(directory):
    """sha256 over the sorted (name, file sha256) list of a directory of frames."""
    import hashlib
    h, n, size = hashlib.sha256(), 0, 0
    for p in sorted(directory.iterdir()):
        if p.is_file():
            h.update(f"{p.name} {reflib.sha256_file(p)}\n".encode())
            n += 1
            size += p.stat().st_size
    return h.hexdigest(), n, size


def asset_integrity(root, a):
    """(state, detail) with state in present-verified | missing | mismatch."""
    p = rel_to_path(root, a["path"])
    if not p.exists():
        return "missing", str(p)
    if a.get("kind") == "directory":
        digest, n, size = tree_hash(p)
    else:
        digest, size = reflib.sha256_file(p), p.stat().st_size
    if size != a["bytes"] or digest != a["sha256"]:
        return "mismatch", f"bytes {size} vs {a['bytes']}, sha256 {digest[:12]} vs {a['sha256'][:12]}"
    return "present-verified", ""


def selected(lib, ids):
    if not ids:
        return [lib.by_id[i] for i in lib.ids()]
    return [lib.get(i) for i in ids]


def update_record(root, rid, fn):
    """Read-modify-write one catalog record under the catalog lock (other writers may have changed the file)."""
    with reflib.Lock(root):
        cat = reflib.load_catalog(root)
        rec = next((r for r in cat["references"] if r["id"] == rid), None)
        if rec is None:
            rec = {"id": rid}
            cat["references"].append(rec)
        fn(rec)
        reflib.save_catalog(root, cat)


def set_asset(rec, asset):
    assets = [a for a in rec.get("assets", []) if a["role"] != asset["role"]]
    rec["assets"] = assets + [asset]


def intake_lines(root):
    text = (root / "INBOX.md").read_text(encoding="utf-8")
    text = text.split("## Intake", 1)[1] if "## Intake" in text else text
    for line in text.splitlines():
        m = re.match(r"\s*(https?://\S+)(?:\s+—\s+(.*))?", line)
        if m:
            yield m.group(1), (m.group(2) or "").strip()


# ---------- commands ----------

def cmd_archive(lib, args):
    root = lib.root
    inbox, library = root / "INBOX.md", root / "LIBRARY.md"
    with reflib.Lock(root):
        original = inbox.read_bytes()
        header, marker, body = original.decode().partition("## Intake")
        if not marker:
            die("Missing ## Intake in INBOX.md")
        ready, pending = [], []
        for line in body.splitlines(keepends=True):
            url = line.split()[0] if line.lstrip().startswith(("https://", "http://")) else None
            ref = lib.find(url) if url else None
            if ref and url in ref.get("intake_urls", []) and all(
                (asset := lib.asset(ref, role)) and asset_integrity(root, asset)[0] == "present-verified"
                for role in ("video", "audio", "transcript")
            ):
                ready.append(line)
            else:
                pending.append(line)
        if ready:
            prior = library.read_bytes() if library.exists() else b"# Library\n\n## Processed\n\n"
            if inbox.read_bytes() != original:
                die("Inbox changed during verification. Retry archive.")
            # Publish the library first so interruption cannot lose a submission.
            for path, data in ((library, prior + (b"" if prior.endswith(b"\n") else b"\n") + "".join(ready).encode()),
                               (inbox, (header + marker + "".join(pending)).encode())):
                tmp = root / ".locks" / (path.name + ".tmp")
                tmp.write_bytes(data)
                os.replace(tmp, path)
        print(f"Archived {len(ready)} submissions")


def cmd_intake(lib, args):
    root, today = lib.root, datetime.date.today().isoformat()
    unknown, known = [], 0
    for url, note in ([(args.url, "")] if args.url else intake_lines(root)):
        r = lib.find(url)
        if r:
            known += 1
            def add_alias(rec):
                for field in ("intake_urls", "source_urls"):
                    if url not in rec.setdefault(field, []):
                        rec[field].append(url)
            if any(url not in r.get(field, []) for field in ("intake_urls", "source_urls")):
                update_record(root, r["id"], add_alias)
        else:
            unknown.append((url, note))
    print(f"intake: {known} known, {len(unknown)} not in catalog")
    if not unknown:
        return
    if not args.fetch_metadata:
        for u, _ in unknown:
            print("  NEW ", u)
        print("Run `intake --fetch-metadata` to resolve them with yt-dlp (metadata only, no media).")
        return
    ytdlp = find_ytdlp(root)
    for url, note in unknown:
        r = subprocess.run([ytdlp, "--no-playlist", "--skip-download", "--dump-json", "--no-warnings", url],
                           capture_output=True, text=True, timeout=180)
        if r.returncode != 0:
            print("  ERR ", url, (r.stderr.strip().splitlines() or ["yt-dlp failed"])[-1])
            continue
        d = json.loads(r.stdout.strip().splitlines()[-1])
        platform = reflib.platform_of(url)
        rid = reflib.ref_id(platform, d["id"])
        v = lambda k: reflib.UNKNOWN if d.get(k) in (None, "") else d[k]  # noqa: E731
        up = v("upload_date")
        up = f"{up[:4]}-{up[4:6]}-{up[6:]}" if up != reflib.UNKNOWN else up

        def fill(rec, url=url, note=note):
            new = "platform" not in rec
            rec.update(platform=platform, platform_id=d["id"])
            rec.setdefault("canonical_url", v("webpage_url"))
            for key in ("source_urls", "intake_urls"):
                if url not in rec.setdefault(key, []):
                    rec[key].append(url)
            rec.setdefault("original_ids", {})
            if new:
                rec["note"] = note or reflib.UNKNOWN
                rec["metadata"] = {"creator": v("uploader"), "creator_id": v("uploader_id"), "title": v("title"),
                                   "description": v("description"), "publication_date": up,
                                   "duration_s": v("duration"), "language": v("language"),
                                   "category": reflib.UNKNOWN}
                rec["metadata_source"] = {"tool": "yt-dlp --skip-download --dump-json", "via": "scripts/refs.py intake",
                                          "observed": today}
                rec.setdefault("assets", [])
                rec.setdefault("duplicates", [])
            snaps = [s for s in rec.get("engagement_snapshots", []) if s["observed"] != today]
            snaps.append({"observed": today, "source": "yt-dlp metadata via scripts/refs.py intake",
                          "view_count": v("view_count"), "like_count": v("like_count"),
                          "comment_count": v("comment_count"), "share_count": v("repost_count")})
            rec["engagement_snapshots"] = sorted(snaps, key=lambda s: s["observed"])
        update_record(root, rid, fill)
        print("  OK  ", url, "->", rid)


def cmd_lookup(lib, args):
    ref = lib.get(args.key)
    if args.path:
        print(lib.asset_path(ref, args.path))
        return
    print(json.dumps(lib.describe(ref), indent=2, ensure_ascii=False))


def cmd_status(lib, args):
    refs = selected(lib, args.ids)
    roles = sorted({a["role"] for r in refs for a in r.get("assets", [])},
                   key=lambda x: (["video", "audio", "transcript"] + [x]).index(x))
    counts = {role: 0 for role in roles}
    rows = []
    for r in refs:
        av = lib.availability(r)
        for role, state in av.items():
            counts[role] += state == "present"
        rows.append((r["id"], {role: av.get(role, "-") for role in roles}))
    if args.json:
        print(json.dumps({"library_root": str(lib.root), "references": len(refs), "present": counts,
                          "rows": [{"id": i, **s} for i, s in rows]}, indent=2))
        return
    print(f"library root: {lib.root}\nreferences: {len(refs)}")
    for role in roles:
        print(f"  {role}: {counts[role]}/{len(refs)} present")
    missing = [(i, [k for k, v in s.items() if v == "missing"]) for i, s in rows]
    for i, m in missing:
        if m:
            print(f"  MISSING {i}: {', '.join(m)}")


def cmd_verify(lib, args):
    bad, missing, ok = [], [], 0
    for r in selected(lib, args.ids):
        for a in r.get("assets", []):
            state, detail = asset_integrity(lib.root, a)
            if state == "present-verified":
                ok += 1
            elif state == "missing":
                missing.append(f"{r['id']} {a['role']}")
            else:
                bad.append(f"{r['id']} {a['role']}: {detail}")
    unresolved = [u for u in reflib.submitted_urls(lib.root) if not lib.find(u)]
    print(f"verified: {ok}  missing: {len(missing)}  mismatched: {len(bad)}  unresolved intake URLs: {len(unresolved)}")
    for line in bad:
        print("  MISMATCH", line)
    for line in missing:
        print("  MISSING ", line)
    for u in unresolved:
        print("  NEW     ", u)
    if bad or (args.strict and (missing or unresolved)):
        sys.exit(1)


def export_narration(root, rid, asset):
    if asset.get("properties",{}).get("review_status","").startswith("Unusable"):
        die("No reliable spoken transcript available for "+rid)
    source = rel_to_path(root, asset["path"])
    transcript = reflib.read_transcript(source)
    content = transcript.get("text")
    if content is None:
        content = " ".join(word["text"] for word in transcript["words"])
    destination = root / "research" / rid / "narration.txt"
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = root / ".locks" / f"{rid}.txt.tmp"
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, destination)
    print(f"Spoken transcript: {destination}")


def cmd_sync(lib, args):
    root = lib.root
    refs = selected(lib, args.ids)
    if args.narration:
        if not args.ids or args.frames:
            die("--narration requires explicit IDs or URLs and cannot be combined with --frames")
        args.audio = args.transcribe = True
    model = None
    failed = False
    for ref in refs:
        rid = ref["id"]
        mdir = root / "media" / rid
        with reflib.Lock(root, name=f"ref-{rid}"):
            ref = reflib.Library(root).get(rid)  # fresh copy under the per-reference lock
            reuse_audio = False
            if args.narration:
                for role in ("transcript", "audio"):
                    item = lib.asset(ref, role)
                    state = asset_integrity(root, item)[0] if item else "missing"
                    if state == "mismatch":
                        die(f"{rid} {role} failed integrity verification")
                    if state == "present-verified":
                        break
                    if (mdir / ("transcript.json" if role == "transcript" else "audio.wav")).exists():
                        die(f"{rid} has uncatalogued {role}. Check it before continuing.")
                if state == "present-verified":
                    if role == "transcript":
                        export_narration(root, rid, item)
                        continue
                    aa = item
                    reuse_audio = True
            if not reuse_audio:
                # video
                va = lib.asset(ref, "video")
                vstate = asset_integrity(root, va)[0] if va else "missing"
                if vstate == "mismatch":
                    print(f"MISMATCH {rid} video: left untouched; investigate with `verify {rid}`")
                    failed = True
                    continue
                if vstate == "missing":
                    if any(mdir.glob("video.*")):
                        die(f"{rid} has an existing uncatalogued video. Check it before downloading.")
                    if not args.allow_download:
                        print(f"MISSING  {rid} video (not downloaded: pass --allow-download for authorized, "
                              f"accessible content)")
                        failed = True
                        continue
                    url = (ref.get("intake_urls") or ref.get("source_urls") or [None])[0]
                    mdir.mkdir(parents=True, exist_ok=True)
                    tmpdir = mdir / f".dl.tmp-{os.getpid()}"
                    tmpdir.mkdir(exist_ok=True)
                    r = subprocess.run([find_ytdlp(root), "--no-playlist", "--no-warnings", "-f", VIDEO_FORMAT, "--merge-output-format",
                                        "mp4", "-o", str(tmpdir / "video.%(ext)s"), url], capture_output=True, text=True)
                    got = next(tmpdir.glob("video.*"), None)
                    if r.returncode != 0 or not got:
                        shutil.rmtree(tmpdir, ignore_errors=True)
                        print(f"ERR      {rid} download failed: {(r.stderr.strip().splitlines() or ['?'])[-1]}")
                        failed = True
                        continue
                    dest = mdir / got.name
                    os.replace(got, dest)
                    shutil.rmtree(tmpdir, ignore_errors=True)
                    va = {"role": "video", "path": f"media/{rid}/{dest.name}", "sha256": reflib.sha256_file(dest),
                          "bytes": dest.stat().st_size, "properties": reflib.ffprobe(dest),
                          "provenance": {"origin": "downloaded", "source_url": url,
                                         "date": datetime.date.today().isoformat(),
                                         "produced_by": f"yt-dlp -f '{VIDEO_FORMAT}' --merge-output-format mp4"}}
                    update_record(root, rid, lambda rec, a=va: set_asset(rec, a))
                    print(f"OK       {rid} video downloaded")
                video = rel_to_path(root, va["path"])

                # audio (16 kHz mono wav)
                aa = lib.asset(ref, "audio")
                if args.audio and (not aa or asset_integrity(root, aa)[0] == "missing"):
                    wav = mdir / "audio.wav"
                    tmp = mdir / f".audio.tmp-{os.getpid()}.wav"
                    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1",
                                        "-ar", "16000", str(tmp)], capture_output=True, text=True)
                    if r.returncode != 0:
                        tmp.unlink(missing_ok=True)
                        print(f"ERR      {rid} ffmpeg audio: {r.stderr.strip()[-200:]}")
                        failed = True
                        continue
                    os.replace(tmp, wav)
                    aa = {"role": "audio", "path": f"media/{rid}/audio.wav", "sha256": reflib.sha256_file(wav),
                          "bytes": wav.stat().st_size, "properties": reflib.ffprobe(wav),
                          "provenance": {"origin": "derived", "from": va["path"], "date": datetime.date.today().isoformat(),
                                         "produced_by": "ffmpeg -vn -ac 1 -ar 16000"}}
                    update_record(root, rid, lambda rec, a=aa: set_asset(rec, a))
                    print(f"OK       {rid} audio")

            # transcript (whisper.cpp word timestamps)
            ta = lib.asset(ref, "transcript")
            if args.transcribe and (not ta or asset_integrity(root, ta)[0] == "missing"):
                if not aa or asset_integrity(root, aa)[0] == "missing":
                    print(f"MISSING  {rid} audio: add --audio to transcribe")
                    continue
                try:
                    import librosa
                    from pywhispercpp.model import Model
                except ImportError:
                    die(f"transcription needs pywhispercpp and librosa; install them in {root / '.venv'} (README)")
                model = model or Model(WHISPER_MODEL, n_threads=os.cpu_count() or 4, redirect_whispercpp_logs_to=None)
                wav = rel_to_path(root, aa["path"])
                audio, _ = librosa.load(str(wav), sr=16000)
                (lang, prob), _ = model.auto_detect_language(audio)
                words = []
                for s in model.transcribe(str(wav), token_timestamps=True, max_len=1, split_on_word=True,
                                          language="auto", print_progress=False):
                    if s.text.strip():
                        words.append({"start": s.t0 / 100, "end": s.t1 / 100, "text": s.text.strip()})
                tpath = mdir / "transcript.json"
                reflib.write_json_atomic(tpath, {"id": rid, "model": f"whisper.cpp {WHISPER_MODEL}", "language": lang,
                                                 "language_probability": round(float(prob), 3),
                                                 "text": " ".join(w["text"] for w in words), "words": words})
                ta = {"role": "transcript", "path": f"media/{rid}/transcript.json",
                      "sha256": reflib.sha256_file(tpath), "bytes": tpath.stat().st_size,
                      "properties": {"model": f"whisper.cpp {WHISPER_MODEL}", "language": lang,
                                     "language_probability": round(float(prob), 3), "word_count": len(words),
                                     "timestamps": "word level, seconds",
                                     "review_status": "machine transcript (whisper.cpp), local only, unreviewed"},
                      "provenance": {"origin": "derived", "from": aa["path"], "date": datetime.date.today().isoformat(),
                                     "produced_by": "whisper.cpp via pywhispercpp, word timestamps"}}
                update_record(root, rid, lambda rec, a=ta: set_asset(rec, a))
                print(f"OK       {rid} transcript ({len(words)} words)")

            if args.narration:
                export_narration(root, rid, ta)

            # frames and contact sheet at a fixed sampling rate
            if args.frames:
                fps = args.frames
                tag = f"{fps:g}fps"
                role = f"frames_{tag}"
                fa = lib.asset(ref, role)
                fdir = mdir / f"frames-{tag}"
                if not fa or asset_integrity(root, fa)[0] == "missing":
                    if fdir.exists():
                        print(f"SKIP     {rid} {fdir} exists but is not catalogued; remove it or catalog it first")
                        continue
                    tmp = mdir / f".frames-{tag}.tmp-{os.getpid()}"
                    tmp.mkdir(parents=True, exist_ok=True)
                    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf", f"fps={fps}",
                                        "-q:v", "3", str(tmp / "%05d.jpg")], capture_output=True, text=True)
                    if r.returncode != 0:
                        shutil.rmtree(tmp, ignore_errors=True)
                        print(f"ERR      {rid} ffmpeg frames: {r.stderr.strip()[-200:]}")
                        continue
                    os.replace(tmp, fdir)
                    digest, n, size = tree_hash(fdir)
                    fa = {"role": role, "kind": "directory", "path": f"media/{rid}/frames-{tag}", "sha256": digest,
                          "bytes": size, "properties": {"frames": n, "fps": fps,
                                                        "naming": "%05d.jpg; frame k covers t = (k-1)/fps seconds"},
                          "provenance": {"origin": "derived", "from": va["path"],
                                         "date": datetime.date.today().isoformat(),
                                         "produced_by": f"ffmpeg -vf fps={fps} -q:v 3"}}
                    update_record(root, rid, lambda rec, a=fa: set_asset(rec, a))
                    print(f"OK       {rid} {n} frames at {tag}")
                crole = f"contact_sheet_{tag}"
                ca = lib.asset(ref, crole)
                if not ca or asset_integrity(root, ca)[0] == "missing":
                    n = fa["properties"]["frames"]
                    cols = 6
                    sheet = mdir / f"contact-sheet-{tag}.jpg"
                    tmp = mdir / f".contact-sheet-{tag}.tmp-{os.getpid()}.jpg"
                    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "1", "-i",
                                        str(fdir / "%05d.jpg"), "-vf",
                                        f"scale=216:-1,tile={cols}x{math.ceil(n / cols)}", "-frames:v", "1",
                                        "-q:v", "3", str(tmp)], capture_output=True, text=True)
                    if r.returncode != 0:
                        tmp.unlink(missing_ok=True)
                        print(f"ERR      {rid} contact sheet: {r.stderr.strip()[-200:]}")
                        continue
                    os.replace(tmp, sheet)
                    ca = {"role": crole, "path": f"media/{rid}/{sheet.name}", "sha256": reflib.sha256_file(sheet),
                          "bytes": sheet.stat().st_size,
                          "properties": {"tiles": n, "columns": cols, "tile_width_px": 216,
                                         "order": "left to right, top to bottom, same order as the frames"},
                          "provenance": {"origin": "derived", "from": fa["path"],
                                         "date": datetime.date.today().isoformat(),
                                         "produced_by": f"ffmpeg scale=216:-1,tile={cols}xN"}}
                    update_record(root, rid, lambda rec, a=ca: set_asset(rec, a))
                    print(f"OK       {rid} contact sheet {tag}")
        print(f"DONE     {rid}")

    if args.narration and failed:
        sys.exit(1)


def cmd_rollback(lib, args):
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    sib = Path(args.siblings_root).resolve() if args.siblings_root else lib.root.parent
    counts = {}
    for e in manifest["entries"]:
        if not e.get("new_path"):
            continue
        target = sib / Path(*e["old_path"].split("/"))
        src = rel_to_path(lib.root, e["new_path"])
        if target.exists():
            same = target.stat().st_size == e["source_bytes"] and reflib.sha256_file(target) == e["source_sha256"]
            state = "original present, verified" if same else "original present but differs: left alone"
        elif not src.exists() or reflib.sha256_file(src) != e["source_sha256"]:
            state = "cannot restore: central copy missing or changed"
        elif args.apply:
            reflib.copy_verified(src, target, e["source_sha256"])
            state = "restored, verified"
        else:
            state = "would restore (pass --apply)"
        counts[state] = counts.get(state, 0) + 1
        if args.verbose or not state.startswith("original present, verified"):
            print(f"{state}: {e['old_path']}")
    print(json.dumps(counts, indent=2))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help=f"library root (default: ${reflib.ROOT_ENV} or this repository)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("archive", help="move verified submissions from INBOX.md to LIBRARY.md")
    p = sub.add_parser("intake")
    p.add_argument("--url", help="resolve just this submitted URL")
    p.add_argument("--fetch-metadata", action="store_true", help="resolve unknown URLs with yt-dlp (no media)")
    p = sub.add_parser("lookup")
    p.add_argument("key", help="reference ID, original ID or URL")
    p.add_argument("--path", metavar="ROLE", help="print only this asset's absolute path (video, audio, transcript, ...)")
    p = sub.add_parser("status")
    p.add_argument("ids", nargs="*")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("verify")
    p.add_argument("ids", nargs="*")
    p.add_argument("--strict", action="store_true", help="also fail on missing media or unresolved intake URLs")
    p = sub.add_parser("sync")
    p.add_argument("ids", nargs="*")
    p.add_argument("--narration", action="store_true", help="reuse transcript or audio first, then export spoken text")
    p.add_argument("--allow-download", action="store_true", help="download missing videos (authorized content only)")
    p.add_argument("--audio", action="store_true", help="extract 16 kHz mono audio.wav if missing")
    p.add_argument("--transcribe", action="store_true", help="whisper.cpp transcript if missing")
    p.add_argument("--frames", type=float, metavar="FPS", help="frames at FPS plus a contact sheet, if missing")
    p = sub.add_parser("rollback")
    p.add_argument("--manifest", required=True)
    p.add_argument("--siblings-root", help="folder holding original repositories (default: library root's parent)")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    try:
        lib = reflib.Library(args.root)
        {"archive": cmd_archive, "intake": cmd_intake, "lookup": cmd_lookup, "status": cmd_status, "verify": cmd_verify,
         "sync": cmd_sync, "rollback": cmd_rollback}[args.cmd](lib, args)
    except reflib.LibraryError as e:
        die(str(e))


if __name__ == "__main__":
    main()
