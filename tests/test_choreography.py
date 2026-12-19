import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import choreography as c


class Timing(unittest.TestCase):
    def test_missing_fit_and_cut_break_runs(self):
        speed = np.zeros((13, 4))
        speed[0] = np.nan
        speed[1:7, 2] = .2
        speed[8:11] = np.nan
        self.assertEqual([e.kind for e in c.detect(speed, [4/12])], ["Push", "Cut"])

    def test_profiles(self):
        self.assertEqual(c.profile([1, 1, 2, 2, 3, 3]), "Ease in")
        self.assertEqual(c.profile([3, 3, 2, 2, 1, 1]), "Ease out")

    def test_onset_used_once(self):
        r = dict(anchors=[0, 1, 1.5, None], ev=[c.Event(.9, 1.3, "Pan", 2, "")])
        self.assertEqual(len(c.offsets(r)), 1)
        self.assertAlmostEqual(c.offsets(r)[0][1], -.1)
