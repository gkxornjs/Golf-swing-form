"""Assemble result.json (without detailRef/poseRef) and detail.json bodies (schema 0.4.0)."""

from __future__ import annotations

import time
import warnings as _warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from golfswing import PIPELINE_VERSION, RESULT_SCHEMA_VERSION
from golfswing import baseline as B
from golfswing import constants as C
from golfswing import features as Fe
from golfswing import rules as R
from golfswing.catalog import Catalog
from golfswing.segment import WARNING_MESSAGES, assess_events
from golfswing.sequence import PoseSequence, utc_now

EXTRA_WARNING_MESSAGES = {
    "HANDEDNESS_ASSUMED": "손잡이 정보가 없어 오른손 골퍼로 가정하고 분석했습니다.",
    "FPS_METADATA_SUSPECT": "슬로모션 등으로 영상 프레임레이트 정보가 실제와 다를 수 있어 템포 값이 부정확할 수 있습니다.",
    "LOW_VISIBILITY_SEGMENT": "일부 구간에서 관절이 잘 보이지 않아 해당 구간 지표가 부정확할 수 있습니다.",
}
WARNING_ORDER = ["HANDEDNESS_ASSUMED", "ADDRESS_NOT_STABLE", "IMPACT_UNCERTAIN", "FINISH_NOT_CAPTURED",
                 "LOW_VISIBILITY_SEGMENT", "FPS_METADATA_SUSPECT", "BASELINE_NOT_FOUND", "BASELINE_INVALID",
                 "BASELINE_VIEW_MISMATCH", "BASELINE_CLUB_TYPE_MISMATCH", "BASELINE_MODEL_MISMATCH"]


def warning_message(code: str) -> str:
    return (WARNING_MESSAGES.get(code) or EXTRA_WARNING_MESSAGES.get(code)
            or B.BASELINE_WARNING_MESSAGES[code])


@dataclass
class ReportRequest:
    analysis_id: str
    video_id: str
    camera_view: str
    club_type: str
    handedness: str | None = None        # None -> RIGHT + HANDEDNESS_ASSUMED
    started_at: float | None = None      # time.perf_counter() at handler start
    extra_warnings: list[str] = field(default_factory=list)


def _nanmean(x: np.ndarray) -> float:
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore", RuntimeWarning)
        return float(np.nanmean(x))


def low_visibility(seq: PoseSequence) -> bool:
    for _, a, b in C.PHASES:
        s, e = seq.events[a], seq.events[b]
        if _nanmean(seq.visibility[s:e + 1][:, C.CORE_JOINTS]) < C.VISIBILITY_THRESHOLD:
            return True
    return False


def swing_warnings(seq: PoseSequence) -> list[str]:
    codes = list(assess_events(seq.body, seq.times, seq.events))
    if seq.source_fps >= 100:
        codes.append("FPS_METADATA_SUSPECT")
    if low_visibility(seq):
        codes.append("LOW_VISIBILITY_SEGMENT")
    return codes


def analyse_swing(seq: PoseSequence, handedness: str, camera_view: str, club_type: str,
                  cat: Catalog) -> tuple[R.SwingInput, list[dict], float]:
    """Series + checks for one sequence. Returns (swing input, checks, target direction)."""
    direction = Fe.target_sign(B.up_pixels(seq), handedness, camera_view, seq.events["ADDRESS"])
    series = Fe.compute_series(seq.image, seq.width, seq.height, seq.scale, handedness, camera_view,
                               seq.events["ADDRESS"], direction)
    sw = R.SwingInput(times=seq.times, events=seq.events, visibility=seq.visibility, series=series,
                      handedness=handedness, warnings=swing_warnings(seq))
    return sw, R.evaluate_checks(sw, camera_view, club_type, cat), direction


def _pt(p: np.ndarray, nd: int) -> list[float] | None:
    return [round(float(p[0]), nd), round(float(p[1]), nd)] if np.isfinite(p).all() else None


def build_report(user: PoseSequence, req: ReportRequest, cat: Catalog,
                 baseline: PoseSequence | None = None,
                 baseline_warnings: list[str] | None = None) -> tuple[dict, dict]:
    """Return (result without detailRef/poseRef, detail)."""
    view, club = req.camera_view, req.club_type
    assumed = req.handedness is None
    hand = req.handedness or "RIGHT"
    sw, checks, direction = analyse_swing(user, hand, view, club, cat)
    summary = R.summarize(checks, cat)

    codes: list[str] = (["HANDEDNESS_ASSUMED"] if assumed else []) + sw.warnings + list(req.extra_warnings)
    comparison = detail_baseline = None
    if baseline is not None:
        b_sw, b_checks, b_dir = analyse_swing(baseline, baseline.handedness, view, baseline.club_type, cat)
        if baseline.club_type != club:
            codes.append("BASELINE_CLUB_TYPE_MISMATCH")
        if baseline.extractor.get("model") != user.extractor.get("model"):
            codes.append("BASELINE_MODEL_MISMATCH")
        precision = {u: cat.value_precision(u) for u in cat.scoring["valuePrecision"]}
        comparison, detail_baseline = B.compare_baseline(
            user, hand, sw.series, direction, checks, baseline, b_sw.series, b_dir, b_checks, view, precision)
    codes += list(baseline_warnings or [])
    uniq = [c for c in WARNING_ORDER if c in set(codes)]
    warnings_out = [{"code": c, "message": warning_message(c)} for c in uniq]

    ev = user.events
    tempo = B.tempo(user)
    tc = next((c for c in checks if c["metricId"] == "TEMPO_RATIO" and c["value"] is not None), None)
    if tc is not None:
        tempo["ratio"] = tc["value"]
    result: dict[str, Any] = {
        "schemaVersion": RESULT_SCHEMA_VERSION,
        "analysisId": req.analysis_id,
        "videoId": req.video_id,
        "status": "COMPLETED",
        "cameraView": view,
        "clubType": club,
        "handedness": {"value": hand, "assumed": assumed},
        "completedAt": utc_now(),
    }
    if req.started_at is not None:
        result["processingMs"] = max(0, int((time.perf_counter() - req.started_at) * 1000))
    result["pipeline"] = {"pipelineVersion": PIPELINE_VERSION,
                          "mediapipeVersion": user.extractor.get("mediapipeVersion", "unknown"),
                          "model": user.extractor.get("model", "unknown"),
                          "rulesVersion": cat.version}
    result["warnings"] = warnings_out
    result["swing"] = {
        "poseQuality": {"detectedFrameRatio": round(float(user.detected_ratio), 3),
                        "interpolatedRatio": round(float(user.interpolated_ratio), 3)},
        "events": [{"event": e, "frame": int(ev[e]), "timeSec": round(float(user.times[ev[e]]), 3)}
                   for e in C.EVENTS],
        "phases": [{"phase": p, "range": B.frame_range(user, a, b)} for p, a, b in C.PHASES],
        "tempo": tempo,
    }
    result["summary"] = summary
    result["checks"] = checks
    if comparison is not None:
        result["baselineComparison"] = comparison

    # ------------------------------------------------------------ detail
    canon = Fe.canonical_body(user.body, hand, direction)
    hands = (canon[:, C.L_WRIST] + canon[:, C.R_WRIST]) / 2
    a, f = ev["ADDRESS"], ev["FINISH"]
    time_series = []
    for sid in Fe.series_for_view(view):
        unit, conf = Fe.SERIES[sid][0], Fe.SERIES[sid][1][view]
        nd = cat.value_precision(unit)
        vals = sw.series[sid]
        time_series.append({"seriesId": sid, "unit": unit, "confidence": conf,
                            "values": [None if not np.isfinite(v) else round(float(v), nd) for v in vals]})
    detail: dict[str, Any] = {
        "schemaVersion": RESULT_SCHEMA_VERSION,
        "analysisId": req.analysis_id,
        "joints": list(C.JOINTS),
        "skeletonEdges": [list(e) for e in C.SKELETON_EDGES],
        "video": {"width": int(user.width), "height": int(user.height), "fps": round(float(user.fps), 3),
                  "frameCount": user.frame_count, "durationSec": round(user.duration_sec, 3)},
        "timeSec": [round(float(t), 3) for t in user.times],
        "landmarks": [[_pt(p, 4) for p in frame] for frame in user.image],
        "visibility": [[round(float(min(1.0, max(0.0, v))), 2) for v in row] for row in user.visibility],
        "events": {e: int(ev[e]) for e in C.EVENTS},
        "timeSeries": time_series,
        "handPath": {"startFrame": int(a), "points": [_pt(p, 3) for p in hands[a:f + 1]]},
    }
    overlays = R.check_overlays(checks, user.image, user.width, user.height, user.scale, ev, hand)
    if overlays:
        detail["checkOverlays"] = overlays
    if detail_baseline is not None:
        detail["baseline"] = detail_baseline
    return result, detail
