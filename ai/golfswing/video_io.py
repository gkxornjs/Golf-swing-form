"""Video probing and frame iteration (pipeline.md section 2).

OpenCV (FFmpeg backend) is the primary decoder. If OpenCV cannot open or decode
the file (e.g. a build without HEVC), frames are read through an ``ffmpeg``
subprocess pipe as raw rgb24.

Frames are yielded as RGB uint8 arrays *after* the optional crop and downscale.
Times are seconds in the original video, so they stay valid for syncing with the
source file even when ``start``/``end`` trimming is used.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Iterator

import numpy as np

from golfswing import constants as C
from golfswing.errors import AnalysisError


@dataclass(frozen=True)
class Crop:
    x: int
    y: int
    w: int
    h: int

    @classmethod
    def parse(cls, text: str | None) -> "Crop | None":
        if not text:
            return None
        parts = [p.strip() for p in text.split(",")]
        if len(parts) != 4:
            raise ValueError("crop must be 'x,y,w,h' in source pixels")
        x, y, w, h = (int(round(float(p))) for p in parts)
        if w <= 0 or h <= 0 or x < 0 or y < 0:
            raise ValueError("crop must have x,y >= 0 and w,h > 0")
        return cls(x, y, w, h)

    def validate(self, width: int, height: int) -> None:
        if self.x + self.w > width or self.y + self.h > height:
            raise ValueError(
                f"crop {self.x},{self.y},{self.w},{self.h} exceeds frame {width}x{height}")


@dataclass
class VideoInfo:
    path: str
    width: int  # after rotation metadata is applied
    height: int
    source_fps: float
    frame_count: int
    duration_sec: float
    size_bytes: int
    backend: str  # "opencv" | "ffmpeg"


@dataclass
class Frame:
    index: int  # sampled index, 0-based
    time_sec: float  # time in the original video
    rgb: np.ndarray  # HxWx3 uint8 (cropped, resized)


# --------------------------------------------------------------------------- probe

def _probe_opencv(path: str) -> VideoInfo | None:
    import cv2

    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            return None
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        ok, frame = cap.read()  # first frame gives the displayed (rotated) size
        if not ok or frame is None:
            return None
        h, w = frame.shape[:2]
    finally:
        cap.release()
    duration = count / fps if fps > 0 and count > 0 else 0.0
    return VideoInfo(path, w, h, fps, count, duration, os.path.getsize(path), "opencv")


def _probe_ffprobe(path: str) -> VideoInfo | None:
    if not shutil.which("ffprobe"):
        return None
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
           "-show_format", "-of", "json", path]
    try:
        out = subprocess.run(cmd, capture_output=True, check=True, timeout=60).stdout
        meta = json.loads(out)
        st = meta["streams"][0]
    except (subprocess.SubprocessError, KeyError, IndexError, json.JSONDecodeError):
        return None
    w, h = int(st["width"]), int(st["height"])
    rotation = 0
    for sd in st.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = int(float(sd["rotation"]))
    rotation = int(st.get("tags", {}).get("rotate", rotation))
    if abs(rotation) % 180 == 90:
        w, h = h, w
    num, _, den = str(st.get("avg_frame_rate") or st.get("r_frame_rate", "0/1")).partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    duration = float(st.get("duration") or meta.get("format", {}).get("duration") or 0.0)
    count = int(st.get("nb_frames") or round(duration * fps))
    return VideoInfo(path, w, h, fps, count, duration, os.path.getsize(path), "ffmpeg")


def probe_video(path: str, backend: str = "auto") -> VideoInfo:
    """Read container metadata. Raises AnalysisError on missing/undecodable files."""
    if not os.path.isfile(path):
        raise AnalysisError("VIDEO_NOT_FOUND", detail={"path": os.path.basename(path)})
    info = None
    if backend in ("auto", "opencv"):
        info = _probe_opencv(path)
    if info is None and backend in ("auto", "ffmpeg"):
        info = _probe_ffprobe(path)
    if info is None:
        raise AnalysisError("VIDEO_DECODE_FAILED")
    return info


def frame_stride(source_fps: float, target_fps: float = C.TARGET_FPS) -> int:
    """Integer stride so that the sampled rate is about ``target_fps`` (never above ~30)."""
    if source_fps <= target_fps * 1.05:
        return 1
    return max(1, int(round(source_fps / target_fps)))


def check_video_limits(info: VideoInfo, *, start: float | None = None, end: float | None = None,
                       max_seconds: float = C.MAX_VIDEO_SECONDS,
                       min_seconds: float = C.MIN_VIDEO_SECONDS,
                       max_bytes: int = C.MAX_VIDEO_BYTES) -> float:
    """Validate size, fps and (trimmed) duration. Returns the effective duration."""
    if info.size_bytes > max_bytes:
        raise AnalysisError("VIDEO_UNSUPPORTED", detail={"sizeBytes": info.size_bytes,
                                                         "maxBytes": max_bytes})
    if info.source_fps < C.MIN_SOURCE_FPS:
        raise AnalysisError("VIDEO_UNSUPPORTED", detail={"sourceFps": round(info.source_fps, 3),
                                                         "minFps": C.MIN_SOURCE_FPS})
    s = max(0.0, start or 0.0)
    e = info.duration_sec if end is None or info.duration_sec <= 0 else min(end, info.duration_sec)
    if end is not None and info.duration_sec <= 0:
        e = end
    duration = max(0.0, e - s)
    if info.duration_sec > 0 or end is not None:
        if duration > max_seconds + 1e-6:
            raise AnalysisError("VIDEO_TOO_LONG", detail={"durationSec": round(duration, 3),
                                                          "maxDurationSec": max_seconds})
        if duration < min_seconds:
            raise AnalysisError("VIDEO_TOO_SHORT", detail={"durationSec": round(duration, 3),
                                                           "minDurationSec": min_seconds})
    return duration


# --------------------------------------------------------------------------- frames

def _postprocess(rgb: np.ndarray, crop: Crop | None, max_long_side: int | None) -> np.ndarray:
    import cv2

    if crop is not None:
        rgb = rgb[crop.y:crop.y + crop.h, crop.x:crop.x + crop.w]
    if max_long_side:
        h, w = rgb.shape[:2]
        long_side = max(h, w)
        if long_side > max_long_side:
            s = max_long_side / long_side
            rgb = cv2.resize(rgb, (max(1, round(w * s)), max(1, round(h * s))),
                             interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(rgb)


def _iter_opencv(info: VideoInfo, stride: int, start: float, end: float | None,
                 crop: Crop | None, max_long_side: int | None,
                 max_seconds: float | None) -> Iterator[Frame]:
    import cv2

    cap = cv2.VideoCapture(info.path)
    if not cap.isOpened():
        raise AnalysisError("VIDEO_DECODE_FAILED")
    try:
        raw_idx = 0  # index among frames at/after start
        out_idx = 0
        last_t = -1.0
        fps = info.source_fps or C.TARGET_FPS
        n_read = 0
        while True:
            if not cap.grab():
                break
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            if not math.isfinite(t) or (t <= last_t and n_read > 0):
                t = n_read / fps  # unreliable timestamps -> nominal
            n_read += 1
            last_t = t
            if t + 1e-6 < start:
                continue
            if end is not None and t > end + 1e-6:
                break
            if max_seconds is not None and t - start > max_seconds + 0.5:
                raise AnalysisError("VIDEO_TOO_LONG", detail={"maxDurationSec": max_seconds,
                                                              "stoppedAtSec": round(t, 3)})
            take = raw_idx % stride == 0
            raw_idx += 1
            if not take:
                continue
            ok, bgr = cap.retrieve()
            if not ok or bgr is None:
                raise AnalysisError("VIDEO_DECODE_FAILED", detail={"frame": n_read - 1})
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            yield Frame(out_idx, t, _postprocess(rgb, crop, max_long_side))
            out_idx += 1
        if n_read == 0:
            raise AnalysisError("VIDEO_DECODE_FAILED")
    finally:
        cap.release()


def _iter_ffmpeg(info: VideoInfo, stride: int, start: float, end: float | None,
                 crop: Crop | None, max_long_side: int | None,
                 max_seconds: float | None) -> Iterator[Frame]:
    if not shutil.which("ffmpeg"):
        raise AnalysisError("VIDEO_DECODE_FAILED", detail={"reason": "ffmpeg not found"})
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", info.path]
    if end is not None:
        cmd += ["-t", f"{max(0.0, end - start):.3f}"]
    elif max_seconds is not None:
        cmd += ["-t", f"{max_seconds + 0.6:.3f}"]
    cmd += ["-an", "-sn", "-vsync", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    w, h = info.width, info.height
    frame_bytes = w * h * 3
    fps = info.source_fps or C.TARGET_FPS
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    n_read = 0
    out_idx = 0
    try:
        assert proc.stdout is not None
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            t = start + n_read / fps
            take = n_read % stride == 0
            n_read += 1
            if max_seconds is not None and t - start > max_seconds + 0.5:
                raise AnalysisError("VIDEO_TOO_LONG", detail={"maxDurationSec": max_seconds,
                                                              "stoppedAtSec": round(t, 3)})
            if not take:
                continue
            rgb = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            yield Frame(out_idx, t, _postprocess(rgb, crop, max_long_side))
            out_idx += 1
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
    if n_read == 0:
        raise AnalysisError("VIDEO_DECODE_FAILED", detail={"backend": "ffmpeg"})


def iter_frames(info: VideoInfo, *, start: float | None = None, end: float | None = None,
                crop: Crop | None = None, stride: int | None = None,
                max_long_side: int | None = C.MAX_LONG_SIDE_PX,
                max_seconds: float | None = None, backend: str | None = None) -> Iterator[Frame]:
    """Yield sampled frames. ``backend`` defaults to the one that probed the file."""
    if crop is not None:
        crop.validate(info.width, info.height)
    stride = stride or frame_stride(info.source_fps)
    backend = backend or info.backend
    s = max(0.0, start or 0.0)
    if backend == "opencv":
        return _iter_opencv(info, stride, s, end, crop, max_long_side, max_seconds)
    if backend == "ffmpeg":
        return _iter_ffmpeg(info, stride, s, end, crop, max_long_side, max_seconds)
    raise ValueError(f"unknown backend {backend}")



# --------------------------------------------------------------------------- cuts

CUT_MIN_DIFF = 6.0     # mean abs grey difference (0-255) of 48x64 thumbnails
CUT_ISOLATION = 3.0    # must exceed this multiple of the neighbouring differences


def thumbnail(rgb: np.ndarray) -> np.ndarray:
    import cv2

    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return cv2.resize(g, (48, 64), interpolation=cv2.INTER_AREA).astype(np.float32)


def detect_cuts(diffs: np.ndarray) -> list[int]:
    """Hard cuts from consecutive-frame thumbnail differences.

    diffs[i] = difference between sampled frames i-1 and i (diffs[0] = 0).
    A cut is an isolated spike: >= CUT_MIN_DIFF and >= CUT_ISOLATION x the largest
    difference within +-2 frames. Fast body motion (a downswing) raises several
    neighbouring differences together, so it is not isolated. Returns the first
    frame index of each new shot.
    """
    d = np.asarray(diffs, dtype=float)
    cuts = []
    for i in range(1, len(d)):
        if d[i] < CUT_MIN_DIFF:
            continue
        nb = np.concatenate([d[max(1, i - 2):i], d[i + 1:i + 3]])
        if nb.size == 0 or d[i] >= CUT_ISOLATION * nb.max():
            cuts.append(i)
    return cuts
