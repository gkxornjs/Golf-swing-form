"""PoseSequence: in-memory form of pose.json (contracts/pose/pose-sequence.md).

``build_sequence`` runs pipeline steps (4)-(6): quality gates, interpolation,
smoothing, two-pass normalization and swing segmentation.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import numpy as np

from golfswing import POSE_SCHEMA_VERSION, PIPELINE_VERSION
from golfswing import constants as C
from golfswing import normalize as N
from golfswing import segment as S
from golfswing.errors import AnalysisError


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class PoseSequence:
    kind: str
    camera_view: str
    club_type: str
    handedness: str
    width: int
    height: int
    source_fps: float
    fps: float
    frame_stride: int
    times: np.ndarray          # (F,)
    detected: np.ndarray       # (F,) bool
    image: np.ndarray          # (F,13,2) NaN = missing
    body: np.ndarray           # (F,13,2)
    visibility: np.ndarray     # (F,13)
    scale: float
    events: dict[str, int]
    phases_source: str = "AUTO"
    detected_ratio: float = 1.0
    interpolated_ratio: float = 0.0
    extractor: dict[str, str] = field(default_factory=lambda: {
        "pipelineVersion": PIPELINE_VERSION, "mediapipeVersion": "unknown", "model": "unknown"})
    created_at: str = field(default_factory=utc_now)
    analysis_id: str | None = None
    pro_golfer_id: str | None = None
    reference_swing_id: str | None = None
    source: dict[str, str] | None = None
    source_video: dict[str, str] | None = None
    schema_version: str = POSE_SCHEMA_VERSION

    @property
    def frame_count(self) -> int:
        return len(self.times)

    @property
    def duration_sec(self) -> float:
        return self.frame_count / self.fps if self.fps > 0 else 0.0

    # ------------------------------------------------------------------ JSON
    def to_dict(self) -> dict[str, Any]:
        def pts(arr: np.ndarray, nd: int) -> list:
            out = []
            for frame in arr:
                out.append([None if not np.isfinite(p).all() else [round(float(p[0]), nd), round(float(p[1]), nd)]
                            for p in frame])
            return out

        d: dict[str, Any] = {"schemaVersion": self.schema_version, "kind": self.kind}
        if self.kind == "REFERENCE":
            d["proGolferId"] = self.pro_golfer_id
            d["referenceSwingId"] = self.reference_swing_id
        else:
            d["analysisId"] = self.analysis_id
        d.update({
            "cameraView": self.camera_view,
            "clubType": self.club_type,
            "handedness": self.handedness,
            "createdAt": self.created_at,
        })
        if self.source:
            d["source"] = dict(self.source)
        if self.source_video:
            d["sourceVideo"] = dict(self.source_video)
        d["extractor"] = dict(self.extractor)
        d["video"] = {
            "width": int(self.width), "height": int(self.height),
            "sourceFps": round(float(self.source_fps), 3), "fps": round(float(self.fps), 3),
            "frameStride": int(self.frame_stride), "frameCount": self.frame_count,
            "durationSec": round(self.duration_sec, 3),
        }
        d["joints"] = list(C.JOINTS)
        d["normalization"] = {"origin": "PELVIS_CENTER", "scaleTorsoLengthPx": round(float(self.scale), 2),
                              "scaleSource": "ADDRESS_MEDIAN", "yAxis": "UP"}
        d["phases"] = {"source": self.phases_source, "events": {k: int(self.events[k]) for k in C.EVENTS}}
        d["quality"] = {"detectedFrameRatio": round(float(self.detected_ratio), 3),
                        "interpolatedRatio": round(float(self.interpolated_ratio), 3)}
        d["frames"] = {
            "timeSec": [round(float(t), 3) for t in self.times],
            "detected": [bool(x) for x in self.detected],
            "image": pts(self.image, 4),
            "body": pts(self.body, 3),
            "visibility": [[round(float(min(1.0, max(0.0, v))), 2) for v in row] for row in self.visibility],
        }
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PoseSequence":
        """Parse pose.json. Raises ValueError on structural problems."""
        major = str(d.get("schemaVersion", "")).split(".")[0]
        if major != POSE_SCHEMA_VERSION.split(".")[0]:
            raise ValueError(f"unsupported pose schemaVersion {d.get('schemaVersion')}")
        if d.get("joints") != C.JOINTS:
            raise ValueError("joint list mismatch")
        fr = d["frames"]
        F = int(d["video"]["frameCount"])

        def arr(key: str) -> np.ndarray:
            rows = fr[key]
            if len(rows) != F:
                raise ValueError(f"frames.{key} length {len(rows)} != frameCount {F}")
            out = np.full((F, 13, 2), np.nan)
            for i, row in enumerate(rows):
                if len(row) != 13:
                    raise ValueError(f"frames.{key}[{i}] must have 13 joints")
                for j, p in enumerate(row):
                    if p is not None:
                        out[i, j] = p
            return out

        times = np.asarray(fr["timeSec"], dtype=float)
        vis = np.asarray(fr["visibility"], dtype=float)
        det = np.asarray(fr["detected"], dtype=bool)
        if len(times) != F or vis.shape != (F, 13) or len(det) != F:
            raise ValueError("frame array lengths do not match frameCount")
        events = {k: int(d["phases"]["events"][k]) for k in C.EVENTS}
        v = d["video"]
        return cls(
            kind=d["kind"], camera_view=d["cameraView"], club_type=d["clubType"],
            handedness=d["handedness"], width=int(v["width"]), height=int(v["height"]),
            source_fps=float(v["sourceFps"]), fps=float(v["fps"]), frame_stride=int(v["frameStride"]),
            times=times, detected=det, image=arr("image"), body=arr("body"), visibility=vis,
            scale=float(d["normalization"]["scaleTorsoLengthPx"]), events=events,
            phases_source=d["phases"]["source"],
            detected_ratio=float(d["quality"]["detectedFrameRatio"]),
            interpolated_ratio=float(d["quality"]["interpolatedRatio"]),
            extractor=dict(d["extractor"]), created_at=d["createdAt"],
            analysis_id=d.get("analysisId"), pro_golfer_id=d.get("proGolferId"),
            reference_swing_id=d.get("referenceSwingId"), source=d.get("source"),
            source_video=d.get("sourceVideo"), schema_version=d["schemaVersion"],
        )

    def save(self, path: str) -> int:
        data = json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        with open(path, "wb") as f:
            f.write(data)
        return len(data)

    @classmethod
    def load(cls, path: str) -> "PoseSequence":
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))


# --------------------------------------------------------------------------- build

@dataclass
class RawPose:
    """Per-frame detector output before cleaning."""
    times: np.ndarray       # (F,)
    detected: np.ndarray    # (F,) bool
    image: np.ndarray       # (F,13,2) image-normalized (full source frame), NaN if not detected
    visibility: np.ndarray  # (F,13)
    width: int
    height: int
    source_fps: float
    fps: float
    frame_stride: int
    cuts: list[int] = field(default_factory=list)  # first frame of each new shot after a hard cut


def build_sequence(raw: RawPose, *, kind: str, camera_view: str, club_type: str, handedness: str,
                   extractor: dict[str, str], manual_events: dict[str, int] | None = None,
                   **ids: Any) -> tuple[PoseSequence, S.Segmentation]:
    """Quality gates -> clean -> normalize (2 pass) -> segment."""
    F = len(raw.times)
    if F == 0:
        raise AnalysisError("POSE_NOT_DETECTED", detail={"frames": 0})
    det_ratio = float(np.mean(raw.detected))
    if det_ratio < C.MIN_DETECTED_RATIO:
        raise AnalysisError("POSE_NOT_DETECTED", detail={"detectedFrameRatio": round(det_ratio, 3)})
    image, interp_ratio = N.clean_landmarks(raw.image, raw.visibility, raw.cuts)
    # coarse gate on the whole clip: without torso joints nothing below works
    trunk = N.core_missing_ratio(image, [C.L_SHOULDER, C.R_SHOULDER, C.L_HIP, C.R_HIP])
    worst = max(trunk, key=trunk.get)
    if trunk[worst] > 0.5:
        raise AnalysisError("LOW_POSE_QUALITY", detail={"joint": worst, "scope": "clip",
                                                        "missingRatio": round(trunk[worst], 3)})
    px = N.to_pixels(image, raw.width, raw.height)
    s0 = N.torso_scale(px)
    if not math.isfinite(s0) or s0 <= 0:
        raise AnalysisError("LOW_POSE_QUALITY", detail={"reason": "torso length unavailable"})
    body0 = N.to_body(image, raw.width, raw.height, s0)
    if manual_events:
        seg = S.manual_segmentation(body0, raw.times, manual_events)
    else:
        try:
            seg = S.detect_swing(body0, raw.times, raw.visibility, handedness=handedness,
                                 camera_view=camera_view, cuts=raw.cuts)
        except AnalysisError as e:
            # if the wrists were missing a lot, that is the more useful explanation
            wr = N.core_missing_ratio(image, [C.L_WRIST, C.R_WRIST])
            worst = max(wr, key=wr.get)
            if e.code == "SWING_NOT_DETECTED" and wr[worst] > C.MAX_CORE_MISSING_RATIO:
                raise AnalysisError("LOW_POSE_QUALITY", detail={
                    "joint": worst, "scope": "clip", "missingRatio": round(wr[worst], 3)}) from e
            raise
    check_swing_quality(image, raw.times, seg.events)
    scale = N.torso_scale(px, N.address_scale_window(raw.times, seg.events["ADDRESS"]))
    if not math.isfinite(scale) or scale <= 0:
        scale = s0
    body = N.to_body(image, raw.width, raw.height, scale)
    seq = PoseSequence(
        kind=kind, camera_view=camera_view, club_type=club_type, handedness=handedness,
        width=raw.width, height=raw.height, source_fps=raw.source_fps, fps=raw.fps,
        frame_stride=raw.frame_stride, times=np.asarray(raw.times, dtype=float),
        detected=np.asarray(raw.detected, dtype=bool), image=image, body=body,
        visibility=np.asarray(raw.visibility, dtype=float), scale=scale,
        events=dict(seg.events), phases_source=seg.source, detected_ratio=det_ratio,
        interpolated_ratio=interp_ratio, extractor=dict(extractor),
        analysis_id=ids.get("analysis_id"), pro_golfer_id=ids.get("pro_golfer_id"),
        reference_swing_id=ids.get("reference_swing_id"), source=ids.get("source"),
        source_video=ids.get("source_video"),
    )
    return seq, seg


TRUNK_JOINTS = [C.L_SHOULDER, C.R_SHOULDER, C.L_HIP, C.R_HIP]
MAX_SINGLE_WRIST_MISSING = 0.5


def check_swing_quality(image: np.ndarray, times: np.ndarray, events: dict[str, int]) -> None:
    """Quality gate on the selected swing only (pipeline.md 4, revised in phase 2).

    ADDRESS .. IMPACT + 0.2 s:
      * shoulders and hips: each missing in at most MAX_CORE_MISSING_RATIO (20%) of frames
      * hands: frames with *both* wrists missing at most 20%, and each single wrist at
        most 50% (face-on, the trail wrist hides behind the head/lead arm at the top;
        the hand signal then follows the visible wrist)
    IMPACT + 0.2 s .. FINISH: only shoulders and hips are checked (wrists behind the
    head in a normal finish are expected).
    Frames outside the swing (waggles, other swings) are not judged.
    """
    a, i, f = events["ADDRESS"], events["IMPACT"], events["FINISH"]
    fps = 1.0 / float(np.median(np.diff(times))) if len(times) > 1 else C.TARGET_FPS
    strict_end = min(f, i + int(round(0.2 * fps)))
    win = image[a:strict_end + 1]

    def fail(joint: str, ratio: float, scope: str) -> AnalysisError:
        return AnalysisError("LOW_POSE_QUALITY", detail={"joint": joint, "scope": scope,
                                                         "missingRatio": round(ratio, 3)})

    trunk = N.core_missing_ratio(win, TRUNK_JOINTS)
    worst = max(trunk, key=trunk.get)
    if trunk[worst] > C.MAX_CORE_MISSING_RATIO:
        raise fail(worst, trunk[worst], "ADDRESS-IMPACT")
    wl, wr = np.isnan(win[:, C.L_WRIST, 0]), np.isnan(win[:, C.R_WRIST, 0])
    both = float((wl & wr).mean()) if len(win) else 0.0
    if both > C.MAX_CORE_MISSING_RATIO:
        raise fail("BOTH_WRISTS", both, "ADDRESS-IMPACT")
    for name, m in (("LEFT_WRIST", wl), ("RIGHT_WRIST", wr)):
        if len(win) and float(m.mean()) > MAX_SINGLE_WRIST_MISSING:
            raise fail(name, float(m.mean()), "ADDRESS-IMPACT")
    if f > strict_end:
        trunk = N.core_missing_ratio(image[strict_end + 1:f + 1], TRUNK_JOINTS)
        worst = max(trunk, key=trunk.get)
        if trunk[worst] > C.MAX_CORE_MISSING_RATIO:
            raise fail(worst, trunk[worst], "FOLLOW_THROUGH")


def raw_from_synthetic(sw: Any, stride: int = 1) -> RawPose:
    """Adapter for golfswing.synthetic.SyntheticSwing."""
    return RawPose(times=sw.times, detected=sw.detected, image=sw.image, visibility=sw.visibility,
                   width=sw.width, height=sw.height, source_fps=sw.fps * stride, fps=sw.fps,
                   frame_stride=stride)
