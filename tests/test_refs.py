"""Tests for the reference library tools. Uses temp directories and tiny clips generated locally with FFmpeg
(no network, no downloads). Run: python3 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))
import reflib  # noqa: E402

A, B, C = "facebook-111", "facebook-222", "facebook-333"


def run(*args, cwd=None, env=None):
    e = {k: v for k, v in os.environ.items() if k != reflib.ROOT_ENV}
    e.update(env or {})
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=cwd, env=e)


def make_clip(path, seconds=3, tone=440):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"testsrc=size=108x192:rate=10:duration={seconds}", "-f", "lavfi", "-i",
                    f"sine=frequency={tone}:duration={seconds}", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(path)], check=True)


class LibraryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="refs-test-"))
        cls.clip = cls.tmp / "clip.mp4"
        make_clip(cls.clip)
        cls.clip2 = cls.tmp / "clip2.mp4"
        make_clip(cls.clip2, tone=660)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.sib = Path(tempfile.mkdtemp(dir=self.tmp))
        self.root = self.sib / "thePlotMarginsReferences"
        nar = self.sib / "thePlotMarginsNarrative"
        (self.root / "catalog").mkdir(parents=True)
        (self.root / "INBOX.md").write_text(
            "# References\n\n## Intake\n\nhttps://www.facebook.com/share/r/AAA\nhttps://www.facebook.com/share/r/BBB/\n"
            "https://www.facebook.com/share/r/CCC\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(nar)], check=True)
        for rid, urls, clip in ((A, ["https://www.facebook.com/share/r/AAA", "https://www.facebook.com/share/r/AAA2/"],
                                 self.clip),
                                (B, ["https://www.facebook.com/share/r/BBB/"], self.clip2),
                                (C, ["https://www.facebook.com/share/r/CCC"], self.clip)):  # C: same bytes as A
            meta = {"id": rid, "platform": "facebook", "submitted_urls": urls, "note": "unknown",
                    "canonical_url": f"https://m.facebook.com/watch/?v={rid.split('-')[1]}&_rdr",
                    "creator": "Tester" if rid != B else "Other", "duration_s": 3.0, "observation_date": "2026-12-12",
                    "view_count": 10, "like_count": "unknown", "transcript_status": "machine transcript"}
            (nar / "references" / "metadata").mkdir(parents=True, exist_ok=True)
            (nar / "references" / "metadata" / f"{rid}.json").write_text(json.dumps(meta), encoding="utf-8")
            m = nar / "media" / rid
            m.mkdir(parents=True)
            shutil.copyfile(clip, m / "video.mp4")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(m / "video.mp4"), "-vn", "-ac", "1",
                            "-ar", "16000", str(m / "audio.wav")], check=True)
            (nar / "references" / "transcripts").mkdir(parents=True, exist_ok=True)
            (nar / "references" / "transcripts" / f"{rid}.json").write_text(json.dumps(
                {"id": rid, "model": "whisper.cpp large-v3-turbo-q5_0", "language": "en",
                 "words": [{"start": 0.12, "end": 0.5, "text": "Hello"}]}), encoding="utf-8")
        for f in ("REFERENCES.md", "references/index.md", "scripts/fetch_metadata.py", "scripts/process_media.py"):
            (nar / f).parent.mkdir(parents=True, exist_ok=True)
            (nar / f).write_text("x", encoding="utf-8")
        self.nar = nar

    def migrate(self):
        r = run(SCRIPTS / "migrate_directors.py", "--root", self.root, "--siblings-root", self.sib)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def refs(self, *args, **kw):
        return run(SCRIPTS / "refs.py", "--root", self.root, *args, **kw)

    def manifest(self):
        return json.loads((self.root / "catalog/migrations/2026-12-12-director-import.json").read_text("utf-8"))

    # --- import, integrity, idempotence ---

    def test_narration_reuses_words_without_video(self):
        self.migrate()
        folder = self.root / "media" / A
        (folder / "video.mp4").rename(folder / "hidden")
        result = self.refs("sync", A, "--narration")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "research" / A / "narration.txt").read_text(), "Hello")
        self.assertFalse((folder / "video.mp4").exists())

    def test_archive(self):
        self.migrate()
        inbox = self.root / "INBOX.md"
        pending = "https://example.org/pending — keep"
        original = inbox.read_text().replace("AAA", "AAA — note")
        inbox.write_text(original + pending)
        self.refs("archive")
        library = self.root / "LIBRARY.md"
        self.assertEqual(library.read_text().splitlines()[-3:], original.splitlines()[-3:])
        self.assertEqual(inbox.read_text().splitlines()[-1], pending)
        before = library.read_bytes()
        self.refs("archive")
        self.assertEqual(before, library.read_bytes())

    def test_import_copies_verified_and_keeps_originals(self):
        self.migrate()
        m = self.manifest()
        self.assertEqual(len(m["entries"]), 9)
        for e in m["entries"]:
            self.assertEqual(e["status"], "copied, verified")
            self.assertTrue(e["readable"])
            self.assertEqual((e["source_sha256"], e["source_bytes"]), (e["dest_sha256"], e["dest_bytes"]))
            self.assertTrue((self.sib / e["old_path"]).exists(), "original must be kept")
            self.assertFalse(Path(e["old_path"]).is_absolute())
        self.assertEqual(m["exact_duplicate_videos"], [[A, C]])
        self.assertEqual(m["intake_urls_without_reference"], [])
        t = json.loads((self.root / "media" / A / "transcript.json").read_text("utf-8"))
        self.assertEqual(t["words"][0]["start"], 0.12, "transcript timestamps preserved byte for byte")
        self.assertNotIn(str(self.sib), (self.root / reflib.CATALOG_REL).read_text("utf-8"),
                         "no machine-specific absolute paths in tracked files")

    def test_repeat_invocation_copies_nothing_and_is_stable(self):
        self.migrate()
        before = [(p, p.read_bytes()) for p in (self.root / "catalog").rglob("*.json")]
        out = self.migrate()
        self.assertIn("'copied_files': 0", out)
        self.assertIn("'skipped_verified': 9", out)
        for p, data in before:
            self.assertEqual(p.read_bytes(), data, p)

    # --- aliases and lookup ---

    def test_lookup_by_id_alias_canonical_and_reel_url(self):
        self.migrate()
        lib = reflib.Library(self.root)
        for key in (A, "https://www.facebook.com/share/r/AAA2", "https://www.facebook.com/share/r/AAA/",
                    "https://www.facebook.com/watch/?v=111", "https://www.facebook.com/reel/111/"):
            self.assertEqual(lib.get(key)["id"], A, key)
        self.assertEqual(lib.get(A)["intake_urls"], ["https://www.facebook.com/share/r/AAA"])
        self.assertIsNone(lib.find("https://www.facebook.com/share/r/aaa"), "share codes are case-sensitive")
        with self.assertRaises(reflib.ReferenceNotFound):
            lib.get("https://www.tiktok.com/@x/video/999")

    def test_lookup_from_sibling_with_env_root_and_missing_library(self):
        self.migrate()
        consumer = self.sib / "thePlotMarginsStoryboard"
        consumer.mkdir()
        r = run(SCRIPTS / "refs.py", "lookup", "https://www.facebook.com/share/r/BBB", "--path", "video",
                cwd=consumer, env={reflib.ROOT_ENV: str(self.root)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(Path(r.stdout.strip()), self.root / "media" / B / "video.mp4")
        r = run(SCRIPTS / "refs.py", "status", cwd=consumer, env={reflib.ROOT_ENV: str(self.sib / "nope")})
        self.assertEqual(r.returncode, 2)
        self.assertIn(reflib.ROOT_ENV, r.stderr)

    # --- missing, interrupted, corrupted ---

    def test_missing_media_is_reported_not_downloaded(self):
        self.migrate()
        (self.root / "media" / B / "video.mp4").unlink()
        (self.root / "media" / B / ".video.mp4.tmp-123").write_bytes(b"partial")  # interrupted copy leftover
        lib = reflib.Library(self.root)
        with self.assertRaises(reflib.MediaMissing) as cm:
            lib.asset_path(B, "video")
        self.assertIn("refs.py status", str(cm.exception))
        r = self.refs("verify")
        self.assertEqual(r.returncode, 0)
        self.assertIn("missing: 1", r.stdout)
        self.assertEqual(self.refs("verify", "--strict").returncode, 1)
        r = self.refs("sync", B)
        self.assertIn("not downloaded", r.stdout)
        self.assertFalse((self.root / "media" / B / "video.mp4").exists())
        self.migrate()  # re-import repairs from the original
        self.assertIn("missing: 0", self.refs("verify").stdout)

    def test_hash_mismatch_fails_verify(self):
        self.migrate()
        with open(self.root / "media" / A / "audio.wav", "r+b") as f:
            f.seek(100)
            f.write(b"\x00\x01\x02\x03")
        r = self.refs("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"MISMATCH {A} audio", r.stdout)

    # --- rollback ---

    def test_rollback_restores_exact_original(self):
        self.migrate()
        orig = self.nar / "media" / B / "video.mp4"
        data = orig.read_bytes()
        orig.unlink()
        man = self.root / "catalog/migrations/2026-12-12-director-import.json"
        r = self.refs("rollback", "--manifest", man, "--siblings-root", self.sib)
        self.assertIn("would restore", r.stdout)
        self.assertFalse(orig.exists())
        r = self.refs("rollback", "--manifest", man, "--siblings-root", self.sib, "--apply")
        self.assertIn("restored, verified", r.stdout)
        self.assertEqual(orig.read_bytes(), data)

    # --- preprocessing reuse ---

    def test_frames_and_contact_sheet_then_skip(self):
        self.migrate()
        r = self.refs("sync", A, "--frames", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("3 frames at 1fps", r.stdout)
        self.assertTrue((self.root / "media" / A / "contact-sheet-1fps.jpg").exists())
        r = self.refs("sync", A, "--frames", "1")
        self.assertNotIn("frames at", r.stdout)
        self.assertIn("verified: 11", self.refs("verify").stdout)
        # migration re-run keeps the derived assets
        self.migrate()
        roles = [a["role"] for a in reflib.Library(self.root).get(A)["assets"]]
        self.assertIn("frames_1fps", roles)
        self.assertIn("contact_sheet_1fps", roles)

    def test_lock_blocks_second_writer(self):
        with reflib.Lock(self.root):
            with self.assertRaises(reflib.LibraryError):
                with reflib.Lock(self.root, timeout=1):
                    pass


class RepositoryHygieneTest(unittest.TestCase):
    def test_secrets_media_and_locks_are_ignored(self):
        if not (REPO / ".git").exists():
            self.skipTest("not a git checkout")
        for p in (".secrets/x.json", "media/facebook-1/video.mp4", "media/facebook-1/transcript.json",
                  ".locks/library.lock", "catalog/.references.json.tmp-1", "x/frame.jpg"):
            r = subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", p])
            self.assertEqual(r.returncode, 0, f"{p} is not ignored")
        r = subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", "catalog/references.json"])
        self.assertEqual(r.returncode, 1, "the catalog must be committable")


if __name__ == "__main__":
    unittest.main()
