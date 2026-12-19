import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


@unittest.skipUnless(
    all(importlib.util.find_spec(m) for m in ("numpy", "reportlab", "PIL")),
    "install requirements.txt for report tests",
)
class ReportTest(unittest.TestCase):
    def test_pause_boundary(self):
        import analyze

        words = [
            dict(start=a, end=b, text="word")
            for a, b in [(0, 0.2), (0.54, 0.8), (1.15, 1.5)]
        ]
        self.assertEqual(
            analyze.group_beats(words, 0.35), [[0, 0.8, 2], [1.15, 1.5, 1]]
        )

    def test_two_cuts_without_audio(self):
        import analyze

        with tempfile.TemporaryDirectory() as temp:
            video = Path(temp) / "sample.mp4"
            cmd = ["ffmpeg", "-v", "error"]
            for color in ["black", "white", "red"]:
                cmd += [
                    "-f",
                    "lavfi",
                    "-i",
                    f"color={color}:size=96x54:rate=10:duration=1",
                ]
            subprocess.run(
                cmd + ["-filter_complex", "concat=n=3:v=1:a=0", str(video)], check=True
            )
            self.assertEqual(analyze.sources([temp, str(video)]), [video])
            metrics = analyze.measure(video, 12)
            self.assertEqual(metrics[5], [1.0, 2.0])
            self.assertEqual(len(metrics[7]), 0)
            video.with_suffix(".json").write_text(
                '{"words":[{"start":0,"end":0.5,"text":"SecretWord"}]}'
            )
            import collection_report as reports

            second = Path(temp) / "solid.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=blue:size=96x54:rate=10:duration=6",
                    str(second),
                ],
                check=True,
            )
            files = [video, second]
            data = reports.pool(files, 12, 0.35)
            self.assertEqual(data["cuts"], 2)
            self.assertEqual(data["stats"]["cuts"][0], 1)
            self.assertEqual(data["stats"]["rate"][0], 20)
            self.assertEqual(data["shot"][0], 2.25)
            self.assertEqual(data["narrated"], 1)
            palette = reports.palette(files)
            self.assertAlmostEqual(sum(palette["shares"]), 100)
            self.assertAlmostEqual(
                palette["shares"][reports.FAMILIES.index("Blue")], 50
            )
            out = Path(temp) / "pooled.pdf"
            reports.render(out, "Synthetic", files, 12, 0.35, None, [])
            self.assertTrue(out.read_bytes().startswith(b"%PDF"))
            self.assertEqual(list(Path(temp).glob("*.pdf")), [out])
            self.assertFalse(list(Path(temp).glob("*.csv")))
