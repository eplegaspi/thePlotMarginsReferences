import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lab_assets as lab


class Assets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.model = self.root / "creative_model/ridiculous-story"
        (self.model / "props").mkdir(parents=True)
        (self.model / "model.json").write_text("{}")
        self.request = {"id": "reader", "kind": "props"}
        self.plan = {"library": "ridiculous-story", "requests": [self.request]}

    def test_numeric_alias_no_rebuild(self):
        for version in ["v2", "v10"]:
            path = self.model / "props/scanner" / version
            path.mkdir(parents=True)
            (path / "scanner.blend").write_bytes(b"fixture")
            (path / "asset.json").write_text('{"file":"scanner.blend","collection":"Scanner"}')
        self.request["aliases"] = ["scanner"]
        with patch.object(lab, "build") as builder:
            result = lab.run(self.root, self.plan, True)[0]
            self.assertIn("/v10/", result["path"])
            builder.assert_not_called()
        (path / "scanner.blend").unlink()
        with self.assertRaises(ValueError):
            lab.run(self.root, self.plan, True)

    def test_shared_opt_in_and_missing(self):
        folder = self.root / "assets/models/hoodie"
        folder.mkdir(parents=True)
        (folder / "hoodie.glb").write_bytes(b"fixture")
        self.assertEqual(lab.run(self.root, self.plan)[0]["action"], "unresolved")
        with self.assertRaises(ValueError):
            lab.run(self.root, self.plan, True)
        self.request["shared_glb"] = "hoodie"
        self.assertEqual(lab.run(self.root, self.plan)[0]["action"], "shared-source")

    def test_existing_recipe_wins(self):
        recipe = {"id": "reader", "parts": [{"name": "base"}]}
        (self.model / "props/props.json").write_text(json.dumps({"props": [recipe]}))
        self.request["recipe"] = {"id": "reader", "parts": []}
        self.assertEqual(lab.run(self.root, self.plan)[0]["action"], "build-existing")
        self.assertFalse((self.model / "props/reader").exists())

    def test_no_traversal_or_duplicate(self):
        self.request["id"] = "../foreign"
        with self.assertRaises(ValueError):
            lab.run(self.root, self.plan)
        self.request["id"] = "reader"
        self.plan["requests"] *= 2
        with self.assertRaises(ValueError):
            lab.run(self.root, self.plan)
