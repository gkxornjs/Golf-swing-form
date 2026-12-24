"""High-level steps shared by the CLI (and later the Lambda handler)."""

from __future__ import annotations

import json
import logging
import math
import os
import time
import traceback
from dataclasses import dataclass
from typing import Any

import numpy as np

from golfswing import PIPELINE_VERSION
from golfswing import constants as C
from golfswing import normalize as N
from golfswing import schemas
from golfswing import segment as S
from golfswing.compare import CompareRequest, compare
from golfswing.errors import AnalysisError
from golfswing.result_writer import (clear_outputs, default_prefix, error_doc, write_error,
                                     write_success)
from golfswing.sequence import PoseSequence, build_sequence
from golfswing.video_io import Crop, check_video_limits, probe_video

log = logging.getLogger("golfswing")


def log_stage(stage: str, t0: float, **kw: Any) -> None:
    rec = {"stage": stage, "elapsedMs": int((time.perf_counter() - t0) * 1000)}
    rec.update({k: v for k, v in kw.items() if v is not None})
    log.info(json.dumps(rec, ensure_ascii=False))


@dataclass
class ExtractResult:
    sequence: PoseSequence
    segmentation: S.Segmentation
    stats: dict


def extract_sequence(video: str, *, model: str | None = None, detector: Any = None,
                     kind: str = "USER", camera_view: str = "FACE_ON", club_type: str = "DRIVER",
                     handedness: str = "RIGHT", crop: Crop | None = None,
                     start: float | None = None, end: float | None = None,
                     max_seconds: float = C.MAX_VIDEO_SECONDS,
                     manual_events: dict[str, int] | None = None, backend: str | None = None,
                     **ids: Any) -> ExtractResult:
    """Video -> cleaned, normalized, segmented PoseSequence."""
    from golfswing.pose_extract import MediaPipeDetector, extract_raw, mediapipe_version, model_name

    t0 = time.perf_counter()
    info = probe_video(video)
    check_video_limits(info, start=start, end=end, max_seconds=max_seconds)
    log_stage("probe", t0, width=info.width, height=info.height, fps=info.source_fps,
              durationSec=round(info.duration_sec, 3), backend=info.backend)
    own = detector is None
    if own:
        if not model:
            raise ValueError("--model (MediaPipe .task file) is required for video input")
        detector = MediaPipeDetector(model)
        extractor = {"pipelineVersion": PIPELINE_VERSION, "mediapipeVersion": mediapipe_version(),
                     "model": model_name(model)}
    else:
        extractor = getattr(detector, "extractor", None) or {
            "pipelineVersion": PIPELINE_VERSION, "mediapipeVersion": mediapipe_version(),
            "model": getattr(detector, "model_name", "custom")}
    try:
        raw, stats = extract_raw(info, detector, crop=crop, start=start, end=end,
                                 max_seconds=max_seconds if end is None else None, backend=backend)
    finally:
        if own:
            detector.close()
    log_stage("pose", t0, **stats.as_dict())
    if raw.times.size:
        dur = float(raw.times[-1] - raw.times[0]) + 1.0 / max(raw.fps, 1.0)
        if dur > max_seconds + 0.5:
            raise AnalysisError("VIDEO_TOO_LONG", detail={"durationSec": round(dur, 3),
                                                          "maxDurationSec": max_seconds})
    seq, seg = build_sequence(raw, kind=kind, camera_view=camera_view, club_type=club_type,
                              handedness=handedness, extractor=extractor,
                              manual_events=manual_events, **ids)
    log_stage("segment", t0, events=json.dumps(seg.events), confidence=round(seg.confidence, 3))
    out = stats.as_dict()
    out["video"] = {"width": info.width, "height": info.height, "sourceFps": info.source_fps,
                    "durationSec": round(info.duration_sec, 3), "backend": info.backend}
    return ExtractResult(seq, seg, out)


def reassign_events(seq: PoseSequence, events: dict[str, int], source: str = "MANUAL") -> PoseSequence:
    """Replace events and recompute the address-based scale and body coordinates."""
    S.validate_events(events, seq.times, check_durations=False)
    px = N.to_pixels(seq.image, seq.width, seq.height)
    scale = N.torso_scale(px, N.address_scale_window(seq.times, events["ADDRESS"]))
    if not math.isfinite(scale) or scale <= 0:
        scale = seq.scale
    seq.events = {k: int(events[k]) for k in C.EVENTS}
    seq.phases_source = source
    seq.scale = scale
    seq.body = N.to_body(seq.image, seq.width, seq.height, scale)
    return seq


def load_reference(path: str) -> PoseSequence:
    if not os.path.isfile(path):
        raise AnalysisError("REFERENCE_NOT_FOUND", detail={"path": os.path.basename(path)})
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise AnalysisError("REFERENCE_INVALID", detail={"reason": type(e).__name__}) from e
    errs = schemas.errors(doc, "pose")
    if errs:
        raise AnalysisError("REFERENCE_INVALID", detail={"schemaErrors": len(errs), "first": errs[0][:200]})
    try:
        return PoseSequence.from_dict(doc)
    except (ValueError, KeyError, TypeError) as e:
        raise AnalysisError("REFERENCE_INVALID", detail={"reason": str(e)[:200]}) from e


def load_user_pose(path: str) -> PoseSequence:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    schemas.validate(doc, "pose")
    return PoseSequence.from_dict(doc)


@dataclass
class AnalyzeOutcome:
    status: str  # COMPLETED | FAILED
    files: list[str]
    error_code: str | None = None
    segmentation: dict | None = None


def analyze(out_dir: str, *, analysis_id: str, video_id: str, ref_path: str,
            user_video: str | None = None, user_pose: str | None = None,
            camera_view: str | None = None, club_type: str | None = None,
            handedness: str | None = None, model: str | None = None, detector: Any = None,
            crop: Crop | None = None, start: float | None = None, end: float | None = None,
            max_seconds: float = C.MAX_VIDEO_SECONDS, manual_events: dict[str, int] | None = None,
            write_pose: bool = True, prefix: str | None = None,
            allow_user_reference: bool = False, validate: bool = True) -> AnalyzeOutcome:
    """Local equivalent of one Lambda invocation: always ends with result.json or error.json."""
    t0 = time.perf_counter()
    prefix = prefix or default_prefix(analysis_id)
    clear_outputs(out_dir)
    ref_swing_id = None
    pipeline_info = {"pipelineVersion": PIPELINE_VERSION}
    try:
        ref = load_reference(ref_path)
        ref_swing_id = ref.reference_swing_id
        log_stage("reference", t0, frames=ref.frame_count)
        seg_report = None
        if user_pose:
            user = load_user_pose(user_pose)
            hand = handedness or user.handedness
            req_hand: str | None = hand  # the pose file already records a handedness
            view = camera_view or user.camera_view
            club = club_type or user.club_type
            if manual_events:
                user = reassign_events(user, manual_events)
        else:
            if not user_video:
                raise ValueError("user_video or user_pose is required")
            hand = handedness or "RIGHT"
            req_hand = handedness  # None -> RIGHT + HANDEDNESS_ASSUMED
            view = camera_view or ref.camera_view
            club = club_type or ref.club_type
            if view != ref.camera_view:  # fail before the expensive part
                raise AnalysisError("CAMERA_VIEW_MISMATCH", detail={"requested": view,
                                                                    "reference": ref.camera_view})
            ex = extract_sequence(user_video, model=model, detector=detector, kind="USER",
                                  camera_view=view, club_type=club, handedness=hand, crop=crop,
                                  start=start, end=end, max_seconds=max_seconds,
                                  manual_events=manual_events, analysis_id=analysis_id)
            user = ex.sequence
            seg_report = ex.segmentation.report(user.times)
        pipeline_info = {"pipelineVersion": PIPELINE_VERSION,
                         "mediapipeVersion": user.extractor.get("mediapipeVersion", "unknown"),
                         "model": user.extractor.get("model", "unknown")}
        user.analysis_id = analysis_id
        user.kind = "USER"
        req = CompareRequest(analysis_id=analysis_id, video_id=video_id, camera_view=view,
                             club_type=club, user_handedness=req_hand, started_at=t0)
        result, detail = compare(user, ref, req, allow_user_reference=allow_user_reference)
        log_stage("compare", t0, score=result["summary"]["overallScore"])
        files = write_success(out_dir, prefix, result, detail,
                              user.to_dict() if write_pose else None, validate=validate)
        log_stage("write", t0, files=len(files))
        return AnalyzeOutcome("COMPLETED", files, segmentation=seg_report)
    except AnalysisError as e:
        doc = error_doc(analysis_id, e, video_id=video_id, reference_swing_id=ref_swing_id,
                        processing_ms=int((time.perf_counter() - t0) * 1000), pipeline=pipeline_info)
        p = write_error(out_dir, doc, validate=validate)
        log_stage("failed", t0, errorCode=e.code)
        return AnalyzeOutcome("FAILED", [p], error_code=e.code)
    except Exception as e:  # noqa: BLE001 - mirror the Lambda's last-attempt behaviour
        err = AnalysisError("INTERNAL_ERROR", detail={"exception": type(e).__name__})
        doc = error_doc(analysis_id, err, video_id=video_id, reference_swing_id=ref_swing_id,
                        processing_ms=int((time.perf_counter() - t0) * 1000), pipeline=pipeline_info)
        write_error(out_dir, doc, validate=validate)
        log.error(traceback.format_exc())
        raise


def seed_record(seq: PoseSequence, pose_key: str, source_key: str | None) -> dict:
    """pose-sequence.md section 9 seed JSON."""
    return {
        "proGolferId": seq.pro_golfer_id,
        "referenceSwingId": seq.reference_swing_id,
        "cameraView": seq.camera_view,
        "clubType": seq.club_type,
        "handedness": seq.handedness,
        "poseKey": pose_key,
        "sourceVideoKey": source_key,
        "fps": round(float(seq.fps), 3),
        "frameCount": seq.frame_count,
        "durationSec": round(seq.duration_sec, 3),
        "poseSchemaVersion": seq.schema_version,
    }


def summarize_events(seq: PoseSequence) -> dict:
    return {k: {"frame": v, "timeSec": round(float(seq.times[v]), 3)} for k, v in seq.events.items()}


def _np_default(o: Any) -> Any:
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    raise TypeError(type(o))


def dump_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=_np_default)
