"""High-level steps shared by the CLI and the message handler (Lambda flow)."""

from __future__ import annotations

import json
import logging
import math
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from golfswing import PIPELINE_VERSION
from golfswing import constants as C
from golfswing import normalize as N
from golfswing import schemas
from golfswing import segment as S
from golfswing.baseline import load_baseline
from golfswing.catalog import Catalog, load_catalog
from golfswing.errors import AnalysisError
from golfswing.report import ReportRequest, build_report
from golfswing.result_writer import (clear_outputs, default_prefix, error_doc, write_error,
                                     write_success)
from golfswing.sequence import PoseSequence, build_sequence
from golfswing.storage import Sink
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
                     checkpoint: Callable[[], None] | None = None, **ids: Any) -> ExtractResult:
    """Video -> cleaned, normalized, segmented PoseSequence."""
    from golfswing.pose_extract import MediaPipeDetector, extract_raw, mediapipe_version, model_name

    t0 = time.perf_counter()
    info = probe_video(video)
    check_video_limits(info, start=start, end=end, max_seconds=max_seconds)
    if checkpoint:
        checkpoint()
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
    if checkpoint:
        checkpoint()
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
    warnings: list[str] = field(default_factory=list)


Deadline = Callable[[], None]


def analyze(sink: Sink | str, *, analysis_id: str, video_id: str, camera_view: str, club_type: str,
            handedness: str | None, video: str | None = None, pose: str | PoseSequence | None = None,
            baseline: Any = None, baseline_requested: bool = False,
            baseline_analysis_id: str | None = None, model: str | None = None, detector: Any = None,
            crop: Crop | None = None, start: float | None = None, end: float | None = None,
            max_seconds: float = C.MAX_VIDEO_SECONDS, manual_events: dict[str, int] | None = None,
            prefix: str | None = None, catalog: Catalog | str | None = None, validate: bool = True,
            started_at: float | None = None, checkpoint: Deadline | None = None,
            attempt: int | None = None, reraise_internal: bool = True) -> AnalyzeOutcome:
    """One analysis = one Lambda invocation (pipeline.md 1). Always ends with result.json
    (pose -> detail -> result) or error.json.

    Input: ``video`` (needs ``model`` or ``detector``) or an existing ``pose`` (pose.json
    path or PoseSequence, model-free). ``baseline``: bytes/str/dict of the baseline pose.json,
    or None when ``baseline_requested`` and it could not be read (-> BASELINE_NOT_FOUND).
    ``sink``: output directory or a storage sink (plays ``output.prefix``).
    """
    t0 = started_at if started_at is not None else time.perf_counter()
    prefix = prefix or default_prefix(analysis_id)
    if isinstance(sink, str):
        clear_outputs(sink)
    pipeline_info: dict[str, str] = {"pipelineVersion": PIPELINE_VERSION}
    tick = checkpoint or (lambda: None)
    try:
        cat = catalog if isinstance(catalog, Catalog) else load_catalog(catalog)
        seg_report = None
        if pose is not None:
            user = (PoseSequence.from_dict(pose.to_dict()) if isinstance(pose, PoseSequence)
                    else load_user_pose(pose))
            if manual_events:
                user = reassign_events(user, manual_events)
        else:
            if not video:
                raise ValueError("video or pose is required")
            ex = extract_sequence(video, model=model, detector=detector, kind="USER",
                                  camera_view=camera_view, club_type=club_type,
                                  handedness=handedness or "RIGHT", crop=crop, start=start, end=end,
                                  max_seconds=max_seconds, manual_events=manual_events,
                                  analysis_id=analysis_id, checkpoint=tick)
            # analyse what is stored: pose.json precision (4 decimals) -> the result can be
            # recomputed exactly from pose.json (also when it is used as a later baseline)
            user = PoseSequence.from_dict(ex.sequence.to_dict())
            seg_report = ex.segmentation.report(user.times)
        tick()
        user.analysis_id = analysis_id
        user.kind = "USER"
        user.camera_view, user.club_type = camera_view, club_type
        user.handedness = handedness or "RIGHT"
        pipeline_info = {"pipelineVersion": PIPELINE_VERSION,
                         "mediapipeVersion": user.extractor.get("mediapipeVersion", "unknown"),
                         "model": user.extractor.get("model", "unknown")}
        base_seq, base_warn = None, []
        if baseline is not None or baseline_requested:
            bl = load_baseline(baseline, expected_analysis_id=baseline_analysis_id, camera_view=camera_view)
            base_seq = bl.sequence
            if bl.warning:
                base_warn.append(bl.warning)
                log_stage("baseline", t0, warning=bl.warning, reason=bl.detail)
            else:
                log_stage("baseline", t0, frames=base_seq.frame_count)
        req = ReportRequest(analysis_id=analysis_id, video_id=video_id, camera_view=camera_view,
                            club_type=club_type, handedness=handedness, started_at=t0)
        result, detail = build_report(user, req, cat, base_seq, base_warn)
        s = result["summary"]
        log_stage("rules", t0, overallScore=s["overallScore"],
                  phaseScores=json.dumps({p["phaseId"]: p["score"] for p in s["phaseScores"]}))
        tick()
        files = write_success(sink, prefix, result, detail, user.to_dict(), validate=validate)
        log_stage("write", t0, files=len(files))
        return AnalyzeOutcome("COMPLETED", files, segmentation=seg_report,
                              warnings=[w["code"] for w in result["warnings"]])
    except AnalysisError as e:
        doc = error_doc(analysis_id, e, video_id=video_id, baseline_analysis_id=baseline_analysis_id,
                        processing_ms=int((time.perf_counter() - t0) * 1000), pipeline=pipeline_info,
                        attempt=attempt)
        p = write_error(sink, doc, validate=validate)
        log_stage("failed", t0, errorCode=e.code)
        return AnalyzeOutcome("FAILED", [p], error_code=e.code)
    except Exception as e:  # noqa: BLE001 - local CLI mirrors the Lambda's last-attempt behaviour
        if not reraise_internal:
            raise
        err = AnalysisError("INTERNAL_ERROR", detail={"exception": type(e).__name__})
        doc = error_doc(analysis_id, err, video_id=video_id, baseline_analysis_id=baseline_analysis_id,
                        processing_ms=int((time.perf_counter() - t0) * 1000), pipeline=pipeline_info,
                        attempt=attempt)
        write_error(sink, doc, validate=validate)
        log.error(traceback.format_exc())
        raise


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
