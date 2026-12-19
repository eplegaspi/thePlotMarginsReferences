from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import formula
import laboratory as lab


class Formula(unittest.TestCase):
    def test_recurrence_is_not_specificity(self):
        common = [({}, {"opening_push": 1, "other_push": .95})] * 4
        specific = [({}, {"opening_push": 1, "other_push": .2})] * 4
        self.assertFalse(formula.derive(common, [])["decisions"]["camera"])
        self.assertTrue(formula.derive(specific, [])["decisions"]["camera"])
        self.assertFalse(formula.derive(specific[:1], [])["decisions"]["camera"])

    def test_unknown_and_engine_independence(self):
        result = formula.derive([({}, {"address": 1, "dark_exit": True})] * 3, [])
        self.assertEqual(result["tests"]["opening_push"]["status"], "unknown")
        self.assertTrue(result["decisions"]["lighting"])
        study = {"formula": result, "rules": [], "metrics": {}}
        for engine in lab.ENGINES:
            draft = lab.package("model-9-proof", engine, study)
            self.assertEqual(draft["formula.json"], result)
            self.assertIn("address the viewer", draft["planning.md"])
            self.assertNotIn("address the viewer", draft.get("assets.md", ""))

    def test_collection_without_engine(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            study = dict(schema_version=1, sources=[dict(sha256="abc", seconds=5)],
                         formula=formula.derive([], []), rules=[], metrics={})
            path = lab.publish({"study.json": study}, Path(tmp)) / "study.json"
            rules = [dict(axis="acting", when="surprised", do="turn", test="visible?",
                          evidence=[dict(sha256="abc", at=1, seen="turn")])]
            draft = lab.recompile(path, "model-8-demo", "blender", rules=rules)
            self.assertIn("visible?", draft["animation.md"])
            self.assertEqual(json.loads(path.read_text()), study)
