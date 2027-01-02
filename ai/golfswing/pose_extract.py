"""Pose estimation with the MediaPipe Tasks PoseLandmarker (pipeline.md section 3).

mediapipe is imported lazily so that everything else (and the tests) works
without it. The detector is injectable: anything with
``detect(rgb, timestamp_ms) -> np.ndarray (33, 3) [x, y, visibility] | None``.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from golfswing import constants as C
from golfswing.sequence import RawPose
from golfswing.video_io import Crop, VideoInfo, detect_cuts, frame_stride, iter_frames, thumbnail


class Detector(Protocol):
    def detect(self, rgb: np.ndarray, timestamp_ms: int) -> np.ndarray | None: ...

    def close(self) -> None: ...


def mediapipe_version() -> str:
    try:
        from importlib.metadata import version

        return version("mediapipe")
    except Exception:  # noqa: BLE001
        return "unknown"


def model_name(model_path: str) -> str:
    """'/x/pose_landmarker_full.task' -> 'pose_landmarker_full'."""
    return os.path.splitext(os.path.basename(model_path))[0]


class MediaPipeDetector:
    """PoseLandmarker in VIDEO mode, one pose, no segmentation masks."""

    def __init__(self, model_path: str, *, min_detection: float = 0.5, min_presence: float = 0.5,
                 min_tracking: float = 0.5) -> None:
        if not os.path.isfile(model_path):
            raise FileNotFoundError(f"MediaPipe model not found: {model_path}")
        import mediapipe as mp
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions

        self._mp = mp
        options = vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=model_path),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=min_detection,
            min_pose_presence_confidence=min_presence,
            min_tracking_confidence=min_tracking,
            output_segmentation_masks=False,
        )
        self._landmarker = vision.PoseLandmarker.create_from_options(options)

    def detect(self, rgb: np.ndarray, timestamp_ms: int) -> np.ndarray | None:
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        result = self._landmarker.detect_for_video(image, int(timestamp_ms))
        if not result.pose_landmarks:
            return None
        lms = result.pose_landmarks[0]
        return np.array([[lm.x, lm.y, lm.visibility if lm.visibility is not None else 0.0]
                         for lm in lms], dtype=float)

    def close(self) -> None:
        self._landmarker.close()

    def __enter__(self) -> "MediaPipeDetector":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@dataclass
class ExtractStats:
    frames: int
    cuts: list[int]
    detected: int
    elapsed_sec: float
    detect_sec: float

    @property
    def ms_per_frame(self) -> float:
        return 1000.0 * self.detect_sec / max(1, self.frames)

    def as_dict(self) -> dict:
        return {"frames": self.frames, "cuts": list(self.cuts), "detectedFrames": self.detected,
                "elapsedSec": round(self.elapsed_sec, 2), "detectSec": round(self.detect_sec, 2),
                "msPerFrame": round(self.ms_per_frame, 1)}


def extract_raw(info: VideoInfo, detector: Detector, *, crop: Crop | None = None,
                start: float | None = None, end: float | None = None,
                max_seconds: float | None = None, backend: str | None = None,
                ) -> tuple[RawPose, ExtractStats]:
    """Decode + detect every sampled frame. Landmarks are mapped back to the full
    (uncropped) source frame so that overlays on the original video line up."""
    t0 = time.perf_counter()
    stride = frame_stride(info.source_fps)
    times: list[float] = []
    detected: list[bool] = []
    coords: list[np.ndarray] = []
    vis: list[np.ndarray] = []
    detect_sec = 0.0
    last_ms = -1
    cx, cy, cw, ch = (crop.x, crop.y, crop.w, crop.h) if crop else (0, 0, info.width, info.height)
    sel = np.asarray(C.MEDIAPIPE_INDICES)
    diffs: list[float] = []
    prev_thumb = None
    for fr in iter_frames(info, start=start, end=end, crop=crop, stride=stride,
                          max_seconds=max_seconds, backend=backend):
        ts = int(round(fr.time_sec * 1000.0))
        if ts <= last_ms:
            ts = last_ms + 1  # VIDEO mode needs strictly increasing timestamps
        last_ms = ts
        th = thumbnail(fr.rgb)
        diffs.append(0.0 if prev_thumb is None else float(np.abs(th - prev_thumb).mean()))
        prev_thumb = th
        t1 = time.perf_counter()
        lm = detector.detect(fr.rgb, ts)
        detect_sec += time.perf_counter() - t1
        times.append(fr.time_sec)
        if lm is None:
            detected.append(False)
            coords.append(np.full((13, 2), np.nan))
            vis.append(np.zeros(13))
            continue
        lm = np.asarray(lm, dtype=float)[sel]
        xy = np.empty((13, 2))
        xy[:, 0] = (cx + lm[:, 0] * cw) / info.width
        xy[:, 1] = (cy + lm[:, 1] * ch) / info.height
        detected.append(True)
        coords.append(xy)
        vis.append(np.clip(lm[:, 2], 0.0, 1.0))
    n = len(times)
    raw = RawPose(
        times=np.asarray(times, dtype=float),
        detected=np.asarray(detected, dtype=bool),
        image=np.asarray(coords, dtype=float).reshape(n, 13, 2),
        visibility=np.asarray(vis, dtype=float).reshape(n, 13),
        width=info.width, height=info.height, source_fps=info.source_fps,
        fps=info.source_fps / stride if info.source_fps else C.TARGET_FPS, frame_stride=stride,
        cuts=detect_cuts(np.asarray(diffs)),
    )
    stats = ExtractStats(frames=n, cuts=list(raw.cuts), detected=int(np.sum(detected)),
                         elapsed_sec=time.perf_counter() - t0, detect_sec=detect_sec)
    return raw, stats
