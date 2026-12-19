import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import laboratory as lab


class Laboratory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.model = "model-7-study"
        self.clips = []
        for index, length in enumerate([1, 2, 3]):
            path = self.root / f"{index}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            f"testsrc2=size=90x160:rate=12:duration={length}",
                            "-c:v", "mpeg4", str(path)], check=True)
            self.clips.append(path)
        self.sha = lab.reflib.sha256_file(self.clips[0])
        self.rule = dict(axis="editing", when="a clue appears", do="linger", test="Readable?",
                         evidence=[dict(sha256=self.sha, at=.5, seen="test pattern")])

    def test_end_to_end(self):
        first, second, candidate = self.clips
        first.with_suffix(".json").write_text(json.dumps({"words": [
            {"text": "private-token", "start": .1, "end": .4}]}))
        files = lab.build(self.model, "canvas", [first, second], [self.rule], candidate)
        self.assertNotIn("private-token", lab.encode(files))
        metrics = files["study.json"]["metrics"]
        self.assertEqual(metrics["seconds"]["median"], 1.5)
        self.assertEqual(metrics["seconds"]["delta_from_median"], 1.5)
        self.assertEqual(metrics["words_per_min"]["n"], 1)
        self.assertEqual(metrics["mix_median_dbfs"], {"n": 0, "candidate": None})
        self.assertEqual(metrics["motion_fit_pct"]["n"], 2)
        self.assertIn("hypothesis", files["canvas-code.md"])
        dest = lab.publish(files, self.root)
        self.assertEqual(dest, lab.publish(files, self.root))
        for engine in lab.ENGINES:
            other = lab.recompile(dest / "study.json", self.model, engine)
            self.assertEqual(other["study.json"], files["study.json"])
            manifest = other["manifest.json"]
            self.assertFalse(manifest["enabled"])
            self.assertEqual(manifest["supported_engines"], [lab.ENGINES[engine][0]])
            for role, filename in manifest["instructions"].items():
                if role == "assets":
                    self.assertNotIn("Readable?", other[filename])
                    continue
                self.assertIn("Readable?", other[filename])
        (dest / "planning.md").write_text("editor")
        with self.assertRaises(ValueError):
            lab.publish(files, self.root)

    def test_reject_alias_overlap_and_unsafe_name(self):
        first = self.clips[0]
        alias = self.root / "other.mp4"
        alias.write_bytes(first.read_bytes())
        for paths, candidate, model in [([first, alias], None, self.model),
                                        ([first], alias, self.model),
                                        ([first], None, "../escape")]:
            with self.assertRaises(ValueError):
                lab.build(model, "blender", paths, candidate=candidate)

    def test_bind_observations(self):
        with self.assertRaises(ValueError):
            lab.review([self.rule], {"other": 1})
        with self.assertRaises(ValueError):
            lab.review([self.rule], {self.sha: .5})
        self.rule["evidence"] *= 2
        self.assertEqual(lab.review([self.rule], {self.sha: 1})[0]["support"], 1)

    def test_collection_contract(self):
        clip = self.clips[0]
        asset = dict(role="video", sha256=self.sha, path=clip.name, bytes=clip.stat().st_size)
        record = dict(id="fixture", collections=["sample"], assets=[asset], speech_status="unusable")
        lab.reflib.save_catalog(self.root, {"references": [record]})
        self.assertEqual(lab.workflow.collection_files(self.root, "sample"), [clip])
        clip.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            lab.workflow.collection_files(self.root, "sample")
