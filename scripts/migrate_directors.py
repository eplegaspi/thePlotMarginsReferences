"""Import existing reference media from the director repositories into the central library (copy only).

Reads thePlotMarginsNarrative (metadata, media/<id>/video.mp4 + audio.wav, references/transcripts/<id>.json) and
checks the Storyboard and Motion Animatic repositories for reference media. Originals are never modified or removed.
Each file is copied to media/<id>/ via a temp file, hash-verified, probed for readability, then catalogued.
Re-running skips files whose destination already matches the source hash, and stops once the manifest is closed
(status "closed": originals removed after verification). Writes:
  catalog/references.json                          the catalog (merged, not overwritten)
  catalog/migrations/2026-12-12-director-import.json  old -> new mapping, hashes, sizes, inventory, cleanup status

Usage: python3 scripts/migrate_directors.py [--siblings-root ..] [--dry-run]
"""
import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reflib  # noqa: E402

MIGRATION_ID = "2026-12-12-director-import"
NARRATIVE = "thePlotMarginsNarrative"
OTHER_DIRECTORS = ["thePlotMarginsStoryboard", "thePlotMarginsMotionAnimatic"]
MEDIA_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4a", ".mp3", ".wav", ".opus", ".aac", ".flac",
             ".jpg", ".jpeg", ".png", ".webp", ".vtt", ".srt"}
# Narrative readers that still open the original paths; originals stay until these move to the library (prompt 002).
NARRATIVE_READERS = ["scripts/process_media.py", "scripts/text_metrics.py",
                     "evaluations/2026-12-12-evidence-audit/audit.py"]
PRODUCED_BY = {
    "video": "yt-dlp -f 'bv*+ba/b' --merge-output-format mp4 (thePlotMarginsNarrative scripts/process_media.py)",
    "audio": "ffmpeg -vn -ac 1 -ar 16000 from video (thePlotMarginsNarrative scripts/process_media.py)",
    "transcript": "whisper.cpp via pywhispercpp, word timestamps (thePlotMarginsNarrative scripts/process_media.py)",
}


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def intake_urls(root):
    text = (root / "REFERENCES.md").read_text(encoding="utf-8")
    text = text.split("## Intake", 1)[1] if "## Intake" in text else text
    return [m.group(1) for m in (re.match(r"\s*(https?://\S+)", l) for l in text.splitlines()) if m]


def media_scan(repo):
    """Every media-like file in a repository except .git/.venv/.secrets (tracked or not)."""
    out = []
    for p in sorted(repo.rglob("*")):
        rel = p.relative_to(repo)
        if rel.parts and rel.parts[0] in (".git", ".venv", ".secrets"):
            continue
        if p.is_file() and p.suffix.lower() in MEDIA_EXT:
            out.append(rel.as_posix())
    return out


def readable(role, path):
    if role == "transcript":
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return isinstance(d.get("words"), list), None
        except (ValueError, OSError):
            return False, None
    probe = reflib.ffprobe(path)
    want = "video" if role == "video" else "audio"
    return bool(probe and any(s["type"] == want for s in probe["streams"])), probe


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="library root (default: this repository)")
    ap.add_argument("--siblings-root", help="folder holding the director repositories (default: library root's parent)")
    ap.add_argument("--dry-run", action="store_true", help="hash and plan only; copy and write nothing")
    args = ap.parse_args()

    root = Path(args.root).resolve() if args.root else reflib.DEFAULT_ROOT
    sib = Path(args.siblings_root).resolve() if args.siblings_root else root.parent
    nar = sib / NARRATIVE
    if not (nar / "references" / "metadata").is_dir():
        sys.exit(f"Narrative repository not found at {nar}; pass --siblings-root.")

    catalog_path = root / reflib.CATALOG_REL
    with reflib.Lock(root):
        catalog = reflib.load_catalog(root) if catalog_path.exists() else reflib.empty_catalog()
        by_id = {r["id"]: r for r in catalog["references"]}
        intake = set(intake_urls(root))
        intake_keys = {reflib.url_key(u): u for u in intake}
        nar_commit = git(nar, "rev-parse", "HEAD") or reflib.UNKNOWN
        manifest_path = root / "catalog" / "migrations" / f"{MIGRATION_ID}.json"
        prior = {}
        if manifest_path.exists():
            existing = json.loads(manifest_path.read_text("utf-8"))
            if existing.get("status") == "closed":
                # The originals were removed after verification; re-importing would rewrite the record as missing.
                sys.exit(f"{manifest_path.name} is closed (originals removed, consumers integrated); not re-run. "
                         "Restore originals with refs.py rollback if a re-import is ever needed.")
            prior = {e["old_path"]: e["status"] for e in existing["entries"]}
        entries, totals = [], {"copied_bytes": 0, "copied_files": 0, "skipped_verified": 0, "missing": 0}

        for meta_path in sorted((nar / "references" / "metadata").glob("*.json")):
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            old_id = meta["id"]
            platform, pid = old_id.split("-", 1)
            rid = reflib.ref_id(platform, pid)
            rec = by_id.setdefault(rid, {"id": rid})
            rec.update({
                "platform": platform,
                "platform_id": pid,
                "canonical_url": meta.get("canonical_url", reflib.UNKNOWN),
            })
            urls = rec.get("source_urls", [])
            for u in meta["submitted_urls"]:
                if u not in urls:
                    urls.append(u)
            rec["source_urls"] = urls
            rec["intake_urls"] = [intake_keys[reflib.url_key(u)] for u in urls if reflib.url_key(u) in intake_keys]
            rec.setdefault("original_ids", {})[NARRATIVE] = old_id
            rec["note"] = meta.get("note", reflib.UNKNOWN)
            rec["metadata"] = {k: meta.get(k, reflib.UNKNOWN) for k in
                               ("creator", "creator_id", "title", "description", "publication_date", "duration_s",
                                "language", "category")}
            rec["metadata_source"] = {
                "tool": "yt-dlp --skip-download --dump-json",
                "via": f"{NARRATIVE} scripts/fetch_metadata.py",
                "imported_from": f"{NARRATIVE}/references/metadata/{old_id}.json",
                "source_commit": nar_commit,
                "observed": meta.get("observation_date", reflib.UNKNOWN),
            }
            snap = {"observed": meta.get("observation_date", reflib.UNKNOWN),
                    "source": f"yt-dlp metadata via {NARRATIVE}",
                    **{k: meta.get(k, reflib.UNKNOWN) for k in ("view_count", "like_count", "comment_count",
                                                                "share_count")}}
            snaps = [s for s in rec.get("engagement_snapshots", []) if s["observed"] != snap["observed"]]
            rec["engagement_snapshots"] = sorted(snaps + [snap], key=lambda s: s["observed"])
            rec["director_artifacts"] = {NARRATIVE: [p for p in (f"analyses/{old_id}.md",
                                                                  f"references/audio-features/{old_id}.json")
                                                     if (nar / p).exists()]}

            sources = {
                "video": next((nar / "media" / old_id).glob("video.*"), None),
                "audio": nar / "media" / old_id / "audio.wav",
                "transcript": nar / "references" / "transcripts" / f"{old_id}.json",
            }
            dest_names = {"video": None, "audio": "audio.wav", "transcript": "transcript.json"}
            assets = {a["role"]: a for a in rec.get("assets", [])}
            for role, src in sources.items():
                if src is None or not src.exists():
                    old_rel = (f"{NARRATIVE}/media/{old_id}/video.*" if src is None
                               else src.relative_to(sib).as_posix())
                    entries.append({"old_repo": NARRATIVE, "old_id": old_id, "role": role, "old_path": old_rel,
                                    "new_id": rid, "status": "missing at source"})
                    totals["missing"] += 1
                    continue
                name = dest_names[role] or f"video{src.suffix}"
                new_rel = f"media/{rid}/{name}"
                dest = root / new_rel
                src_hash, src_size = reflib.sha256_file(src), src.stat().st_size
                if dest.exists() and dest.stat().st_size == src_size and reflib.sha256_file(dest) == src_hash:
                    # keep the status recorded when the file was first copied
                    status = prior.get(src.relative_to(sib).as_posix(), "already present, verified")
                    totals["skipped_verified"] += 1
                elif args.dry_run:
                    status = "would copy"
                else:
                    reflib.copy_verified(src, dest, src_hash)
                    shutil.copystat(src, dest)
                    status = "copied, verified"
                    totals["copied_bytes"] += src_size
                    totals["copied_files"] += 1
                ok, probe = readable(role, dest) if dest.exists() else (False, None)
                entry = {"old_repo": NARRATIVE, "old_id": old_id, "role": role,
                         "old_path": src.relative_to(sib).as_posix(), "new_id": rid, "new_path": new_rel,
                         "source_sha256": src_hash, "source_bytes": src_size,
                         "dest_sha256": reflib.sha256_file(dest) if dest.exists() else None,
                         "dest_bytes": dest.stat().st_size if dest.exists() else None,
                         "readable": ok, "status": status,
                         "original": "kept, pending cleanup: Narrative readers still use this path"}
                entries.append(entry)
                asset = {"role": role, "path": new_rel, "sha256": src_hash, "bytes": src_size,
                         "provenance": {"origin": "imported", "imported_from": entry["old_path"],
                                        "source_commit": nar_commit, "migration": MIGRATION_ID,
                                        "produced_by": PRODUCED_BY[role]}}
                if probe:
                    asset["properties"] = probe
                if role == "transcript":
                    t = json.loads(src.read_text(encoding="utf-8"))
                    asset["properties"] = {
                        "model": t.get("model", reflib.UNKNOWN), "language": t.get("language", reflib.UNKNOWN),
                        "language_probability": t.get("language_probability", reflib.UNKNOWN),
                        "word_count": len(t.get("words", [])), "timestamps": "word level, seconds",
                        "review_status": meta.get("transcript_status", reflib.UNKNOWN),
                        "file_mtime_utc": datetime.datetime.fromtimestamp(
                            src.stat().st_mtime, datetime.timezone.utc).isoformat(timespec="seconds"),
                    }
                assets[role] = asset
            rec["assets"] = [assets[r] for r in ("video", "audio", "transcript") if r in assets] + \
                            [a for r, a in assets.items() if r not in ("video", "audio", "transcript")]

        catalog["references"] = list(by_id.values())
        # exact duplicates by hash, and possible alternate encodes (same creator, duration within 0.1 s)
        seen, dups = {}, []
        for r in catalog["references"]:
            for a in r.get("assets", []):
                if a["role"] == "video":
                    seen.setdefault(a["sha256"], []).append(r["id"])
        dups = [ids for ids in seen.values() if len(ids) > 1]
        alt = []
        refs = catalog["references"]
        for i, a in enumerate(refs):
            for b in refs[i + 1:]:
                da, db = a["metadata"].get("duration_s"), b["metadata"].get("duration_s")
                if (a["metadata"].get("creator") == b["metadata"].get("creator") and isinstance(da, (int, float))
                        and isinstance(db, (int, float)) and abs(da - db) <= 0.1):
                    alt.append([a["id"], b["id"]])
        for r in refs:
            r["duplicates"] = sorted({x for ids in dups if r["id"] in ids for x in ids} - {r["id"]})
            r["possible_alternate_encodes"] = sorted({x for p in alt if r["id"] in p for x in p} - {r["id"]})

        unmatched_intake = sorted(u for u in intake if not any(u in r.get("intake_urls", []) for r in refs))
        inventory = {
            NARRATIVE: {
                "commit": nar_commit,
                "media_files": media_scan(nar),
                "used_tracked_files": {p: reflib.sha256_file(nar / p) for p in
                                       ["REFERENCES.md", "references/index.md", "scripts/fetch_metadata.py",
                                        "scripts/process_media.py"]},
                "not_migrated": "analyses/, patterns/, evaluations/, skills/, references/audio-features/ and "
                                "analyses/text-metrics.json are Narrative-owned analysis and stay there",
                "readers_of_original_paths": NARRATIVE_READERS,
            },
        }
        for name in OTHER_DIRECTORS:
            repo = sib / name
            inventory[name] = ({"commit": git(repo, "rev-parse", "HEAD") or "no commits",
                                "media_files": media_scan(repo)} if repo.is_dir() else {"status": "not found"})

        manifest = {
            "migration": MIGRATION_ID,
            "date": "2026-12-12",
            "paths": "old_path is relative to the folder holding the repositories; new_path to the library root",
            "rollback": "python3 scripts/refs.py rollback --manifest catalog/migrations/2026-12-12-director-import.json"
                        " [--apply]: copies a verified central file back to its exact old_path if that is missing",
            "inventory": inventory,
            "intake_urls_without_reference": unmatched_intake,
            "exact_duplicate_videos": dups,
            "possible_alternate_encodes": alt,
            "totals": {
                "references": len(refs),
                "files_catalogued": sum(1 for e in entries if e.get("dest_sha256")),
                "bytes_catalogued": sum(e["source_bytes"] for e in entries if e.get("dest_sha256")),
                "missing_at_source": sum(1 for e in entries if e["status"] == "missing at source"),
                "originals_pending_cleanup": sum(1 for e in entries if e.get("original", "").startswith("kept")),
            },
            "entries": entries,
        }
        if args.dry_run:
            print(json.dumps({"this_run": totals, **{k: manifest[k] for k in ("totals", "exact_duplicate_videos",
                                                       "intake_urls_without_reference")}}, indent=2))
            return
        reflib.save_catalog(root, catalog)
        reflib.write_json_atomic(manifest_path, manifest)
    print(f"references: {len(catalog['references'])}  entries: {len(entries)}  {totals}")
    print(f"exact duplicate videos: {dups or 'none'}  possible alternate encodes: {alt or 'none'}")
    print(f"intake URLs without a reference: {unmatched_intake or 'none'}")


if __name__ == "__main__":
    main()
