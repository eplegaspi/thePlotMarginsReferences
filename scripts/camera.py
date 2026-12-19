"""Local optical-flow measurements for aggregate reports. Coordinates follow the screen."""

import subprocess
import numpy as np
import cv2

cv2.setRNGSeed(17)

FPS = 12
WIDTH, HEIGHT = 162, 288
LABELS = (
    "Pan left",
    "Pan right",
    "Tilt up",
    "Tilt down",
    "Zoom out",
    "Zoom in",
    "Roll",
)
cv2.setNumThreads(1)


def track(before, after):
    """Require broad inlier coverage for a translation, scale and roll fit."""
    corners = cv2.goodFeaturesToTrack(before, 180, 0.008, 6, blockSize=5)
    if corners is None or len(corners) < 12:
        return None
    moved, status, error = cv2.calcOpticalFlowPyrLK(
        before, after, corners, None, winSize=(17, 17), maxLevel=3
    )
    good = (status.ravel() == 1) & (error.ravel() < 22)
    a, b = corners[good, 0], moved[good, 0]
    if len(a) < 12:
        return None
    matrix, ok = cv2.estimateAffinePartial2D(
        a, b, method=cv2.RANSAC, ransacReprojThreshold=2, maxIters=250, confidence=0.98
    )
    if matrix is None:
        return None
    keep = ok.ravel().astype(bool)
    if keep.sum() < 12 or keep.mean() < 0.55:
        return None
    coverage = cv2.contourArea(cv2.convexHull(a[keep])) / (WIDTH * HEIGHT)
    if coverage < 0.22:
        return None
    x, y = matrix @ np.array([WIDTH / 2, HEIGHT / 2, 1.0]) - np.array(
        [WIDTH / 2, HEIGHT / 2]
    )
    scale = np.hypot(matrix[0, 0], matrix[1, 0])
    if not 0.8 < scale < 1.25:
        return None
    return (
        np.array(
            [
                -x / WIDTH,
                -y / HEIGHT,
                np.log(scale),
                np.degrees(np.arctan2(matrix[1, 0], matrix[0, 0])),
            ]
        )
        * FPS
    )


def episodes(speed, barriers):
    # Three consecutive samples, allowing one brief same-direction dip.
    events = np.zeros(7, dtype=int)
    for axis, threshold in enumerate([0.09, 0.09, 0.08, 5.0]):
        v = speed[:, axis]
        signs = np.where(np.isfinite(v) & (abs(v) >= threshold), np.sign(v), 0)
        signs[barriers] = 0
        for i in range(1, len(signs) - 1):
            if not barriers[i] and signs[i] == 0 and signs[i - 1] == signs[i + 1]:
                signs[i] = signs[i - 1]
        boundaries = np.flatnonzero(np.diff(np.r_[0, signs, 0]))
        for i, j in zip(boundaries, boundaries[1:]):
            if signs[i] and j - i >= 3:
                events[6 if axis == 3 else 2 * axis + int(signs[i] > 0)] += 1
    return events


def scan(path, threshold=12, *, trace=False):
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "3",
        "-filter_threads",
        "1",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-vf",
        f"fps={FPS},scale={WIDTH}:{HEIGHT}:flags=area",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    rawsize = HEIGHT * WIDTH * 3
    earlier = None
    motion = []
    deltas = []
    color = []
    hist = np.zeros(32768, dtype=np.int64)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        while buf := proc.stdout.read(rawsize):
            frame = np.frombuffer(buf, np.uint8).reshape(HEIGHT, WIDTH, 3)
            gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
            if len(motion) % 6 == 0:
                rgb = frame.reshape(-1, 3).astype(np.int32) // 8
                hist += np.bincount(rgb @ [1024, 32, 1], minlength=32768)
            hsv = cv2.cvtColor(frame, cv2.COLOR_RGB2HSV)
            color.append([gray.mean(), hsv[:, :, 1].mean(), gray.std()])
            delta = (
                0 if earlier is None else cv2.absdiff(earlier, gray).mean() * 100 / 255
            )
            fit = track(earlier, gray) if earlier is not None else None
            motion.append(fit if fit is not None else [np.nan] * 4)
            deltas.append(delta)
            earlier = gray
    if proc.returncode or not motion:
        raise ValueError("Frame sampling failed")
    d = np.asarray(deltas)
    v = np.array(motion)
    valid = np.isfinite(v[:, 0])

    def boundaries(factor):
        cuts = []
        for i in np.flatnonzero(d >= threshold):
            local = np.r_[d[max(1, i - 4) : i], d[i + 1 : i + 5]]
            if (
                len(local)
                and d[i] >= factor * local.mean()
                and not valid[i]
                and (not cuts or i - cuts[-1] >= 3)
            ):
                cuts.append(int(i))
        return cuts

    cuts = boundaries(2.0)
    barrier = np.zeros(len(d), bool)
    barrier[cuts] = True
    return dict(
        **({"velocity": v} if trace else {}),
        frames=len(d),
        duration=len(d) / FPS,
        cuts=[i / FPS for i in cuts],
        sensitive=len(boundaries(1.5)),
        strict=len(boundaries(2.5)),
        camera=episodes(v, barrier).tolist(),
        coverage=float(valid[1:].mean()) if len(d) > 1 else 0.0,
        color=(np.mean(color, axis=0) * 100 / 255).tolist(),
        hist=hist,
    )
