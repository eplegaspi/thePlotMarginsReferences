import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import patterns


class PatternsTest(unittest.TestCase):
    def test_counts(self):
        data = {"text": "Do you know? Why? But here's why. Try it."}
        flags, lengths = patterns.profile(data)
        self.assertEqual(flags, [True] * 6)
        self.assertEqual(lengths, [3, 1, 3, 2])
        self.assertIsNone(patterns.profile(dict(data, language="fr")))
        self.assertIsNone(patterns.profile({"text": "no punctuation"})[0][0])

    def test_sample_binding(self):
        docs = {"a": {"text": "A. B."}, "b": {"text": "New pattern?"}}
        key, records = patterns.collect(["a", "a", "b"], docs.get)
        self.assertEqual(len(records), 2)
        self.assertEqual(key, patterns.collect(["b", "a"], docs.get)[0])
        self.assertNotEqual(key, patterns.collect(["a"], docs.get)[0])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "research" / "reviews"
            folder.mkdir(parents=True)
            (folder / (key + ".json")).write_text(
                json.dumps({"patterns": [{"count": 3}]})
            )
            with self.assertRaises(ValueError):
                patterns.review_for(root, key, 2)
