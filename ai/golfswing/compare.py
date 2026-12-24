"""User vs reference comparison (pipeline.md sections 7-8).

Builds the ``result.json`` body (without ``detailRef``, which the writer adds)
and the ``detail.json`` body defined in analysis-result.schema.json.
"""

from __future__ import annotations

import math
import warnings as _warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from golfswing import PIPELINE_VERSION, RESULT_SCHEMA_VERSION
from golfswing import constants as C
from golfswing import features as Fe
from golfswing.dtw import dtw
from golfswing.errors import AnalysisError
from golfswing.segment import WARNING_MESSAGES, assess_events
from golfswing.sequence import PoseSequence, utc_now

EVENT_KO = {"ADDRESS": "어드레스", "TOP": "백스윙 탑", "IMPACT": "임팩트", "FINISH": "피니시"}

EXTRA_WARNING_MESSAGES = {
    "HANDEDNESS_ASSUMED": "손잡이 정보가 없어 오른손 골퍼로 가정하고 분석했습니다.",
    "MODEL_MISMATCH": "사용자와 프로 스윙의 포즈 추정 모델이 달라 비교 오차가 커질 수 있습니다.",
    "CLUB_TYPE_MISMATCH": "선택한 클럽 종류가 프로 스윙과 달라 일부 차이는 클럽 차이일 수 있습니다.",
    "FPS_METADATA_SUSPECT": "슬로모션 등으로 영상 프레임레이트 정보가 실제와 다를 수 있어 템포 값이 부정확할 수 있습니다.",
    "LOW_VISIBILITY_SEGMENT": "일부 구간에서 관절이 잘 보이지 않아 해당 구간 비교가 부정확할 수 있습니다.",
}


@dataclass
class CompareRequest:
    analysis_id: str
    video_id: str
    camera_view: str
    club_type: str
    user_handedness: str | None = None  # None -> RIGHT + HANDEDNESS_ASSUMED
    extra_warnings: list[str] = field(default_factory=list)
    started_at: float | None = None  # time.perf_counter() at handler start


def _nanmean(x: np.ndarray, axis: int | None = None) -> Any:
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(x, axis=axis)


def _num(x: Any, nd: int) -> float | None:
    if x is None:
        return None
    x = float(x)
    return round(x, nd) if math.isfinite(x) else None


def _avg_at(x: np.ndarray, i: int) -> float:
    lo, hi = max(0, i - 1), min(len(x), i + 2)
    return float(_nanmean(x[lo:hi]))


def _pt(p: np.ndarray, nd: int) -> list[float] | None:
    return [round(float(p[0]), nd), round(float(p[1]), nd)] if np.isfinite(p).all() else None


@dataclass
class Alignment:
    path: list[tuple[int, int]]          # global (user, ref) pairs ADDRESS..FINISH
    phase_pairs: dict[str, list[tuple[int, int]]]
    pair_dist: np.ndarray                 # distance per path pair
    user_to_ref: dict[int, list[int]]


def align(user_feat: np.ndarray, ref_feat: np.ndarray, ue: dict[str, int], re: dict[str, int],
          band: float = C.DTW_BAND) -> Alignment:
    """Event-anchored piecewise DTW."""
    path: list[tuple[int, int]] = []
    dists: list[float] = []
    phase_pairs: dict[str, list[tuple[int, int]]] = {}
    for phase, a, b in C.PHASES:
        u0, u1, r0, r1 = ue[a], ue[b], re[a], re[b]
        p, d = dtw(user_feat[u0:u1 + 1], ref_feat[r0:r1 + 1], band=band)
        pairs = [(u0 + i, r0 + j) for i, j in p]
        phase_pairs[phase] = pairs
        for pair, dist in zip(pairs, d):
            if path and path[-1] == pair:
                continue
            path.append(pair)
            dists.append(float(dist))
    u2r: dict[int, list[int]] = {}
    for u, r in path:
        u2r.setdefault(u, []).append(r)
    return Alignment(path, phase_pairs, np.asarray(dists), u2r)


def _phase_stats(um: np.ndarray, rm: np.ndarray, pairs: list[tuple[int, int]], nd: int) -> dict:
    if not pairs:
        return {"meanDiff": None, "meanAbsDiff": None, "maxAbsDiff": None, "maxAbsDiffUserFrame": None}
    u = np.array([p[0] for p in pairs])
    r = np.array([p[1] for p in pairs])
    diff = um[u] - rm[r]
    ok = np.isfinite(diff)
    if not ok.any():
        return {"meanDiff": None, "meanAbsDiff": None, "maxAbsDiff": None, "maxAbsDiffUserFrame": None}
    k = int(np.argmax(np.where(ok, np.abs(diff), -np.inf)))
    return {"meanDiff": _num(diff[ok].mean(), nd), "meanAbsDiff": _num(np.abs(diff[ok]).mean(), nd),
            "maxAbsDiff": _num(abs(diff[k]), nd), "maxAbsDiffUserFrame": int(u[k])}


def _tempo(seq: PoseSequence) -> dict:
    t, e = seq.times, seq.events
    back = float(t[e["TOP"]] - t[e["ADDRESS"]])
    down = float(t[e["IMPACT"]] - t[e["TOP"]])
    return {"backswingSec": round(back, 3), "downswingSec": round(down, 3),
            "ratio": round(back / down, 2) if down > 0 else 0.0}


def _frame_range(seq: PoseSequence, a: str, b: str) -> dict:
    s, e = seq.events[a], seq.events[b]
    return {"startFrame": int(s), "endFrame": int(e),
            "durationSec": round(float(seq.times[e] - seq.times[s]), 3)}


def _highlight_message(metric: str, event: str, diff: float, unit: str) -> str:
    label = Fe.METRIC_LABEL_KO[metric]
    when = EVENT_KO[event]
    more = "큽니다" if diff > 0 else "작습니다"
    if unit == "DEGREE":
        return f"{when}에서 {label} 값이 프로보다 {abs(diff):.0f}° {more}."
    return f"{when}에서 {label} 값이 프로보다 몸통 길이의 {abs(diff) * 100:.0f}%만큼 {more}."


def _visibility_warning(seq: PoseSequence) -> bool:
    for _, a, b in C.PHASES:
        s, e = seq.events[a], seq.events[b]
        if float(_nanmean(seq.visibility[s:e + 1][:, C.CORE_JOINTS])) < C.VISIBILITY_THRESHOLD:
            return True
    return False


def compare(user: PoseSequence, ref: PoseSequence, req: CompareRequest,
            allow_user_reference: bool = False) -> tuple[dict, dict]:
    """Return (result_without_detailRef, detail)."""
    # ---------------------------------------------------------------- checks
    if ref.kind != "REFERENCE" and not allow_user_reference:
        raise AnalysisError("REFERENCE_INVALID", detail={"kind": ref.kind})
    if req.camera_view != ref.camera_view:
        raise AnalysisError("CAMERA_VIEW_MISMATCH", detail={"requested": req.camera_view,
                                                            "reference": ref.camera_view})
    ref_swing_id = ref.reference_swing_id
    if not ref_swing_id:
        if not allow_user_reference:
            raise AnalysisError("REFERENCE_INVALID", detail={"reason": "referenceSwingId missing"})
        import uuid
        ref_swing_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"user-reference:{ref.analysis_id}"))
    view = req.camera_view
    handed_assumed = req.user_handedness is None
    uh = req.user_handedness or "RIGHT"
    rh = ref.handedness

    warn_codes: list[str] = []
    if handed_assumed:
        warn_codes.append("HANDEDNESS_ASSUMED")
    warn_codes += [w for w in assess_events(user.body, user.times, user.events)]
    warn_codes += list(req.extra_warnings)
    if user.extractor.get("model") != ref.extractor.get("model"):
        warn_codes.append("MODEL_MISMATCH")
    if req.club_type != ref.club_type:
        warn_codes.append("CLUB_TYPE_MISMATCH")
    if user.source_fps >= 100 or ref.source_fps >= 100:
        warn_codes.append("FPS_METADATA_SUSPECT")
    if _visibility_warning(user):
        warn_codes.append("LOW_VISIBILITY_SEGMENT")
    seen: set[str] = set()
    warnings_out = []
    for code in warn_codes:
        if code in seen:
            continue
        seen.add(code)
        msg = WARNING_MESSAGES.get(code) or EXTRA_WARNING_MESSAGES[code]
        warnings_out.append({"code": code, "message": msg})

    # ---------------------------------------------------------------- features
    ue, re_ = user.events, ref.events
    du = Fe.target_sign(_up(user), uh, view, ue["ADDRESS"])
    dr = Fe.target_sign(_up(ref), rh, view, re_["ADDRESS"])
    um = Fe.compute_metrics(user.image, user.width, user.height, user.scale, uh, view, ue["ADDRESS"], du)
    rm = Fe.compute_metrics(ref.image, ref.width, ref.height, ref.scale, rh, view, re_["ADDRESS"], dr)
    uc = Fe.canonical_body(user.body, uh, du)
    rc = Fe.canonical_body(ref.body, rh, dr)
    al = align(Fe.dtw_features(uc), Fe.dtw_features(rc), ue, re_)

    F = user.frame_count
    a_u, f_u = ue["ADDRESS"], ue["FINISH"]

    # aligned reference values per user frame
    def aligned(x: np.ndarray) -> np.ndarray:
        out = np.full((F,) + x.shape[1:], np.nan)
        for u, rs in al.user_to_ref.items():
            out[u] = _nanmean(x[rs], axis=0)
        return out

    # ---------------------------------------------------------------- metrics
    metrics_out = []
    time_series = []
    highlight_cands = []
    for m in Fe.metrics_for_view(view):
        unit, rel = Fe.METRICS[m]
        reliability = rel[view]
        nd = 1 if unit == "DEGREE" else 3
        keyframes = []
        for ev in C.KEYFRAME_EVENTS:
            uv = _avg_at(um[m], ue[ev])
            rv = _avg_at(rm[m], re_[ev])
            diff = uv - rv if math.isfinite(uv) and math.isfinite(rv) else float("nan")
            keyframes.append({"event": ev, "user": _num(uv, nd), "reference": _num(rv, nd),
                              "diff": _num(diff, nd)})
            if reliability != "LOW" and math.isfinite(diff):
                ratio = abs(diff) / C.HIGHLIGHT_THRESHOLD[unit]
                if ratio >= 1.0:
                    highlight_cands.append((ratio, m, ev, diff, unit))
        phases = [{"phase": p, **_phase_stats(um[m], rm[m], al.phase_pairs[p], nd)}
                  for p, _, _ in C.PHASES]
        metrics_out.append({"metricId": m, "unit": unit, "reliability": reliability,
                            "keyframes": keyframes, "phases": phases})
        ref_aligned = aligned(rm[m])
        time_series.append({"metricId": m, "unit": unit,
                            "user": [_num(v, nd) for v in um[m]],
                            "reference": [_num(v, nd) for v in ref_aligned]})
    highlight_cands.sort(key=lambda h: -h[0])
    highlights = [{"metricId": m, "event": ev, "diff": round(diff, 1 if unit == "DEGREE" else 3),
                   "unit": unit, "severity": "MAJOR" if ratio >= 2.0 else "MINOR",
                   "message": _highlight_message(m, ev, diff, unit)}
                  for ratio, m, ev, diff, unit in highlight_cands[:3]]

    # ---------------------------------------------------------------- hand path
    uh_pts = (uc[:, C.L_WRIST] + uc[:, C.R_WRIST]) / 2
    rh_pts = (rc[:, C.L_WRIST] + rc[:, C.R_WRIST]) / 2
    hand_phases = []
    for p, _, _ in C.PHASES:
        pairs = al.phase_pairs[p]
        d = np.array([np.linalg.norm(uh_pts[u] - rh_pts[r]) for u, r in pairs])
        d = d[np.isfinite(d)]
        hand_phases.append({"phase": p, "meanDistance": _num(d.mean(), 3) if d.size else None,
                            "maxDistance": _num(d.max(), 3) if d.size else None})

    finite = al.pair_dist[np.isfinite(al.pair_dist)]
    mean_d = float(finite.mean()) if finite.size else float("inf")
    score = (100.0 * math.exp(-max(0.0, mean_d - C.SCORE_D_FLOOR) / C.SCORE_D0)
             if math.isfinite(mean_d) else 0.0)

    # ---------------------------------------------------------------- overlay
    rc_al = aligned(rc)  # (F,13,2) canonical ref pose per user frame
    ref_in_user = Fe.from_canonical(rc_al, uh, du)
    px = user.image * np.array([user.width, user.height])
    pelvis = (px[:, C.L_HIP] + px[:, C.R_HIP]) / 2
    overlay = []
    for u in range(F):
        if u < a_u or u > f_u or not np.isfinite(pelvis[u]).all():
            overlay.append(None)
            continue
        b = ref_in_user[u]
        x = (pelvis[u, 0] + b[:, 0] * user.scale) / user.width
        y = (pelvis[u, 1] - b[:, 1] * user.scale) / user.height
        overlay.append([_pt(np.array([xx, yy]), 4) for xx, yy in zip(x, y)])

    # ---------------------------------------------------------------- assemble
    events_out = [{"event": ev, "userFrame": int(ue[ev]), "userTimeSec": round(float(user.times[ue[ev]]), 3),
                   "referenceFrame": int(re_[ev]),
                   "referenceTimeSec": round(float(ref.times[re_[ev]]), 3)} for ev in C.EVENTS]
    summary = {
        "overallScore": round(max(0.0, min(100.0, score)), 1),
        "orientation": {"userHandedness": uh, "referenceHandedness": rh,
                        "handednessAssumed": handed_assumed, "mirrored": uh != rh},
        "poseQuality": {
            "user": {"detectedFrameRatio": round(user.detected_ratio, 3),
                     "interpolatedRatio": round(user.interpolated_ratio, 3)},
            "reference": {"detectedFrameRatio": round(ref.detected_ratio, 3),
                          "interpolatedRatio": round(ref.interpolated_ratio, 3)},
        },
        "events": events_out,
        "phases": [{"phase": p, "user": _frame_range(user, a, b), "reference": _frame_range(ref, a, b)}
                   for p, a, b in C.PHASES],
        "tempo": {"user": _tempo(user), "reference": _tempo(ref)},
        "metrics": metrics_out,
        "handPath": {"reliability": Fe.HAND_PATH_RELIABILITY[view], "phases": hand_phases},
        "highlights": highlights,
    }
    import time

    result: dict[str, Any] = {
        "schemaVersion": RESULT_SCHEMA_VERSION,
        "analysisId": req.analysis_id,
        "videoId": req.video_id,
        "referenceSwingId": ref_swing_id,
    }
    if ref.pro_golfer_id:
        result["proGolferId"] = ref.pro_golfer_id
    result.update({
        "status": "COMPLETED",
        "cameraView": view,
        "clubType": req.club_type,
        "completedAt": utc_now(),
    })
    if req.started_at is not None:
        result["processingMs"] = int((time.perf_counter() - req.started_at) * 1000)
    result["pipeline"] = {"pipelineVersion": PIPELINE_VERSION,
                          "mediapipeVersion": user.extractor.get("mediapipeVersion", "unknown"),
                          "model": user.extractor.get("model", "unknown")}
    if warnings_out:
        result["warnings"] = warnings_out
    result["summary"] = summary

    detail = {
        "schemaVersion": RESULT_SCHEMA_VERSION,
        "analysisId": req.analysis_id,
        "joints": list(C.JOINTS),
        "skeletonEdges": [list(e) for e in C.SKELETON_EDGES],
        "user": {
            "video": {"width": user.width, "height": user.height, "fps": round(user.fps, 3),
                      "frameCount": F, "durationSec": round(user.duration_sec, 3)},
            "timeSec": [round(float(t), 3) for t in user.times],
            "landmarks": [[_pt(p, 4) for p in frame] for frame in user.image],
            "visibility": [[round(float(min(1.0, max(0.0, v))), 2) for v in row] for row in user.visibility],
        },
        "reference": {
            "video": {"width": ref.width, "height": ref.height, "fps": round(ref.fps, 3),
                      "frameCount": ref.frame_count, "durationSec": round(ref.duration_sec, 3)},
            "timeSec": [round(float(t), 3) for t in ref.times],
        },
        "referenceOverlay": {"landmarks": overlay},
        "alignment": {"path": [[int(u), int(r)] for u, r in al.path]},
        "timeSeries": time_series,
        "handPath": {
            "user": {"startFrame": int(a_u), "points": [_pt(p, 3) for p in uh_pts[a_u:f_u + 1]]},
            "reference": {"startFrame": int(re_["ADDRESS"]),
                          "points": [_pt(p, 3) for p in rh_pts[re_["ADDRESS"]:re_["FINISH"] + 1]]},
        },
    }
    return result, detail


def _up(seq: PoseSequence) -> np.ndarray:
    P = seq.image * np.array([seq.width, seq.height], dtype=float)
    P[..., 1] *= -1.0
    return P
