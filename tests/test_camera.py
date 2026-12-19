import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import camera
import cv2
import numpy as np


class CameraTest(unittest.TestCase):
    def test_known_transforms(self):
        w, h = camera.WIDTH, camera.HEIGHT
        rng = np.random.default_rng(7)
        frame = rng.integers(0, 255, (h, w), dtype=np.uint8)
        frame = cv2.GaussianBlur(frame, (5, 5), 1)
        for expected, (x, y, angle, scale) in enumerate(
            [
                (3, 0, 0, 1),
                (-3, 0, 0, 1),
                (0, 4, 0, 1),
                (0, -4, 0, 1),
                (0, 0, 0, 0.982),
                (0, 0, 0, 1.018),
                (0, 0, 1, 1),
            ]
        ):
            affine = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
            affine[:, 2] += [x, y]
            after = cv2.warpAffine(frame, affine, (w, h))
            speed = camera.track(frame, after)
            self.assertIsNotNone(speed)
            count = camera.episodes(np.tile(speed, (9, 1)), np.zeros(9, bool))
            self.assertEqual(count.tolist(), np.eye(7, dtype=int)[expected].tolist())

    def test_jitter_and_cut(self):
        values = np.zeros((10, 4))
        values[:, 0] = 0.2
        values[:2, 1] = 0.3
        self.assertEqual(
            camera.episodes(values, np.arange(10) == 4).tolist(), [0, 2, 0, 0, 0, 0, 0]
        )
        self.assertIsNone(
            camera.track(np.zeros((288, 162), np.uint8), np.zeros((288, 162), np.uint8))
        )
