import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import workflow
import script_review
import reflib


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        self.inbox = root / "INBOX.md"
        self.library = root / "LIBRARY.md"
        self.library.write_text("# Library\n## Processed\n")
        self.url = "https://www.youtube.com/watch?v=abcdefghijk"
        self.head = "# Inbox\n## Intake\n"
        self.line = self.url + " — preserve this note\n"
        self.inbox.write_text(self.head + self.line + "clips\nmissing.mp4\n")
        (root / "clips").mkdir()
        self.path = root / "clips" / "one clip.mp4"
        self.path.touch()

    def test_selected_lines(self):
        with patch.object(workflow, "acquire") as remote, patch.object(
            workflow, "prepare"
        ):
            workflow.process(self.root, False, False, lines=[4])
        remote.assert_not_called()
        self.assertEqual(
            self.inbox.read_text(), self.head + self.line + "missing.mp4\n"
        )

    def test_partial(self):
        with patch.object(workflow, "acquire", return_value=None), patch.object(
            workflow, "prepare"
        ) as prep:
            self.assertEqual(workflow.process(self.root, False, False), 1)
        prep.assert_called_once_with(self.path, False)
        self.assertEqual(self.inbox.read_text(), self.head + "missing.mp4\n")
        self.assertTrue(self.library.read_text().endswith(self.line))
        self.assertTrue(self.path.exists())

    def test_directory_failure_and_duplicate(self):
        (self.path.parent / "bad.mov").touch()
        with patch.object(
            workflow, "acquire", side_effect=ValueError("offline")
        ), patch.object(workflow, "prepare"):
            original = self.inbox.read_bytes()
            workflow.process(self.root, True, False, lambda files: {self.path})
            self.assertEqual(self.inbox.read_bytes(), original)

    def test_edit(self):
        original = self.inbox.read_bytes()
        self.inbox.write_text(self.head + "other.mp4")
        with self.assertRaises(RuntimeError):
            workflow.finish(self.root, original, {2})
        self.assertNotIn(self.url, self.library.read_text())

    def test_codex_stub(self):
        def fake(cmd, **kwargs):
            self.assertIn("read-only", cmd)
            self.assertIn("Synthetic middle", kwargs["input"])
            self.assertNotIn("Stop now", kwargs["input"])
            (kwargs["cwd"] / "answer.json").write_text(
                json.dumps(
                    {"items": [dict(index=0, role="Detail", reason="Test example")]}
                )
            )

        with patch.object(script_review.subprocess, "run", side_effect=fake) as call:
            texts = ["Stop now. Synthetic middle. Remember this."]
            script_review.formula(self.root, texts)
            script_review.formula(
                self.root, ["Stop now. Because it works. Remember this."], True
            )
            call.assert_not_called()
            with self.assertRaises(ValueError):
                script_review.formula(self.root, texts, required=True)
            for _ in range(2):
                rows = script_review.formula(self.root, texts, True, True)
                self.assertEqual(rows[-1]["count"], 1)
            self.assertEqual(call.call_count, 1)

    def test_root_commands_in_isolated_copy(self):
        root = self.root
        shutil.copytree(
            REPO / "scripts",
            root / "scripts",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=blue:size=96x54:rate=10:duration=1",
                str(self.path),
            ],
            check=True,
        )
        self.path.with_suffix(".srt").write_text(
            "1\n00:00:00,000 --> 00:00:00,900\nSynthetic speech.\n"
        )
        rid = "youtube-abcdefghijk"
        folder = root / "media" / rid
        folder.mkdir(parents=True)
        target = folder / "video.mp4"
        shutil.copyfile(self.path, target)
        target.with_suffix(".vtt").write_text(
            "WEBVTT\n\n00:00.000 --> 00:00.900\nTest words.\n"
        )
        cat = reflib.empty_catalog()
        cat["references"].append(
            dict(
                id=rid,
                source_urls=[self.url],
                intake_urls=[self.url],
                assets=[
                    dict(
                        role="video",
                        path=target.relative_to(root).as_posix(),
                        bytes=target.stat().st_size,
                        sha256=reflib.sha256_file(target),
                    )
                ],
            )
        )
        reflib.write_json_atomic(root / reflib.CATALOG_REL, cat)
        for script, output in [
            ("extract-narration.py", "narration.txt"),
            ("analysis.py", "analysis.pdf"),
        ]:
            shutil.copyfile(REPO / script, root / script)
            self.inbox.write_text(self.head + self.line + "clips\nclips/one clip.mp4\n")
            result = subprocess.run(
                [sys.executable, str(root / script)],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(self.inbox.read_text(), self.head)
            self.assertEqual(self.library.read_text().count(self.url), 1)
            if script == "analysis.py":
                outputs = list((root / "research").rglob(output))
                self.assertEqual(len(outputs), 1)
                self.assertEqual(outputs[0].parent.parent.name, "collections")
                self.assertFalse(list((root / "research").rglob("timing.csv")))
            else:
                self.assertEqual(len(list((root / "research").glob("*/" + output))), 2)
            self.assertTrue(self.path.exists())

        # Use only the synthetic catalog in this temporary repository.
        nested = folder / "transcript.json"
        nested.write_text(
            json.dumps(
                {
                    "language": "en",
                    "words": 1,
                    "transcript": "Example.",
                    "segments": [
                        {"words": [{"start": 0, "end": 0.7, "word": "Example."}]}
                    ],
                }
            )
        )
        original = nested.read_bytes()
        record = cat["references"][0]
        record["collections"] = ["fixture"]
        record["assets"].append(
            dict(
                role="transcript",
                path=nested.relative_to(root).as_posix(),
                bytes=len(original),
                sha256=reflib.sha256_file(nested),
            )
        )
        reflib.write_json_atomic(root / reflib.CATALOG_REL, cat)
        evidence = {
            "evidence.json": json.dumps(
                {
                    "sha256": reflib.sha256_file(target),
                    "duration_observed_s": 1,
                    "decoded_frames": 10,
                    "cut_candidates": [],
                }
            ),
            "frames.jsonl": "".join(
                json.dumps({"t": i / 10, "pixel_delta": 0}) + "\n" for i in range(10)
            ),
            "picture.json": json.dumps(
                {"frames": [{"luma": 0.1, "contrast": 0, "saturation": 1}]}
            ),
        }
        for name, content in evidence.items():
            file = folder / name
            file.write_text(content)
            record["assets"].append(
                dict(
                    role="imported_" + file.stem,
                    path=file.relative_to(root).as_posix(),
                    bytes=file.stat().st_size,
                    sha256=reflib.sha256_file(file),
                )
            )
        reflib.write_json_atomic(root / reflib.CATALOG_REL, cat)
        self.inbox.write_text(self.head + "do-not-use.mp4\n")
        pdf = root / "research" / "collections" / "fixture" / "analysis.pdf"
        for check in (True, False):
            result = subprocess.run(
                [
                    sys.executable,
                    str(root / "analysis.py"),
                    "--collection",
                    "fixture",
                    *(["--check"] if check else []),
                ],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(pdf.exists(), not check)
            self.assertEqual(nested.read_bytes(), original)
            self.assertEqual(self.inbox.read_text(), self.head + "do-not-use.mp4\n")

        self.assertFalse((root / "research" / rid / "analysis.pdf").exists())
        self.assertFalse(list((root / "research").rglob("timing.csv")))
        previous = pdf.read_bytes()
        (folder / "picture.json").write_text("{}")
        result = subprocess.run(
            [sys.executable, str(root / "analysis.py"), "--collection", "fixture"],
            cwd=root,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(previous, pdf.read_bytes())
