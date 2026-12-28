"""Comparison with a previous swing of the same user (decision 004 D4, pipeline.md 7-8).

Event-anchored piecewise DTW between the current swing and the baseline
``pose.json`` (an earlier analysis), then:
  result.baselineComparison  (analysis-result.schema.json $defs/baselineComparison)
  detail.baseline            ($defs/analysisDetail.properties.baseline)
Baseline problems never fail the analysis: load_baseline() returns a warning code
(BASELINE_NOT_FOUND / BASELINE_INVALID / BASELINE_VIEW_MISMATCH) and the comparison
is skipped.
"""

from __future__ import annotations

import json
import math
import warnings as _warnings
from dataclasses import dataclass
from typing import Any

import numpy as np

from golfswing import POSE_SCHEMA_VERSION
from golfswing import constants as C
from golfswing import features as Fe
from golfswing import schemas
from golfswing.dtw import dtw
from golfswing.sequence import PoseSequence

BASELINE_WARNING_MESSAGES = {
    "BASELINE_NOT_FOUND": "비교할 이전 스윙 데이터를 찾지 못해 이전 스윙 비교를 건너뛰었습니다. 진단 결과는 정상입니다.",
    "BASELINE_INVALID": "이전 스윙 데이터 형식이 맞지 않아 이전 스윙 비교를 건너뛰었습니다. 진단 결과는 정상입니다.",
    "BASELINE_VIEW_MISMATCH": "이전 스윙과 촬영 각도가 달라 이전 스윙 비교를 건너뛰었습니다. 진단 결과는 정상입니다.",
    "BASELINE_CLUB_TYPE_MISMATCH": "이전 스윙과 클럽 종류가 달라 일부 차이는 클럽 차이일 수 있습니다.",
    "BASELINE_MODEL_MISMATCH": "이전 스윙과 포즈 추정 모델이 달라 비교 오차가 커질 수 있습니다.",
}


@dataclass
class BaselineLoad:
    sequence: PoseSequence | None
    warning: str | None            # skip reason (comparison not done) or None
    detail: str | None = None      # developer note for logs


def load_baseline(raw: bytes | str | dict | None, *, expected_analysis_id: str | None,
                  camera_view: str) -> BaselineLoad:
    """Parse/validate a baseline pose.json. ``raw`` None = object not found / no access."""
    if raw is None:
        return BaselineLoad(None, "BASELINE_NOT_FOUND")
    try:
        doc = raw if isinstance(raw, dict) else json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return BaselineLoad(None, "BASELINE_INVALID", "not JSON")
    if not isinstance(doc, dict):
        return BaselineLoad(None, "BASELINE_INVALID", "not an object")
    major = str(doc.get("schemaVersion", "")).split(".")[0]
    if major != POSE_SCHEMA_VERSION.split(".")[0]:
        return BaselineLoad(None, "BASELINE_INVALID", f"schemaVersion {doc.get('schemaVersion')}")
    errs = schemas.errors(doc, "pose")
    if errs:
        return BaselineLoad(None, "BASELINE_INVALID", errs[0][:200])
    try:
        seq = PoseSequence.from_dict(doc)
    except (ValueError, KeyError, TypeError) as e:
        return BaselineLoad(None, "BASELINE_INVALID", str(e)[:200])
    if expected_analysis_id and seq.analysis_id and seq.analysis_id != expected_analysis_id:
        return BaselineLoad(None, "BASELINE_INVALID", "analysisId differs from baseline.analysisId")
    if seq.camera_view != camera_view:
        return BaselineLoad(None, "BASELINE_VIEW_MISMATCH", f"{seq.camera_view} != {camera_view}")
    return BaselineLoad(seq, None)


# --------------------------------------------------------------------------- helpers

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


def up_pixels(seq: PoseSequence) -> np.ndarray:
    P = seq.image * np.array([seq.width, seq.height], dtype=float)
    P[..., 1] *= -1.0
    return P


def frame_range(seq: PoseSequence, a: str, b: str) -> dict:
    s, e = seq.events[a], seq.events[b]
    return {"startFrame": int(s), "endFrame": int(e),
            "durationSec": round(float(seq.times[e] - seq.times[s]), 3)}


def tempo(seq: PoseSequence) -> dict:
    t, e = seq.times, seq.events
    back = float(t[e["TOP"]] - t[e["ADDRESS"]])
    down = float(t[e["IMPACT"]] - t[e["TOP"]])
    return {"backswingSec": round(back, 3), "downswingSec": round(down, 3),
            "ratio": round(back / down, 2) if down > 0 else 0.0}


@dataclass
class Alignment:
    path: list[tuple[int, int]]          # global (current, baseline) pairs ADDRESS..FINISH
    phase_pairs: dict[str, list[tuple[int, int]]]
    pair_dist: np.ndarray                 # distance per path pair
    cur_to_base: dict[int, list[int]]


def align(cur_feat: np.ndarray, base_feat: np.ndarray, ce: dict[str, int], be: dict[str, int],
          band: float = C.DTW_BAND) -> Alignment:
    """Event-anchored piecewise DTW (one DTW per motion phase, joined at the events)."""
    path: list[tuple[int, int]] = []
    dists: list[float] = []
    phase_pairs: dict[str, list[tuple[int, int]]] = {}
    for phase, a, b in C.PHASES:
        u0, u1, r0, r1 = ce[a], ce[b], be[a], be[b]
        p, d = dtw(cur_feat[u0:u1 + 1], base_feat[r0:r1 + 1], band=band)
        pairs = [(u0 + i, r0 + j) for i, j in p]
        phase_pairs[phase] = pairs
        for pair, dist in zip(pairs, d):
            if path and path[-1] == pair:
                continue
            path.append(pair)
            dists.append(float(dist))
    c2b: dict[int, list[int]] = {}
    for u, r in path:
        c2b.setdefault(u, []).append(r)
    return Alignment(path, phase_pairs, np.asarray(dists), c2b)


def _phase_stats(cm: np.ndarray, bm: np.ndarray, pairs: list[tuple[int, int]], nd: int) -> dict:
    empty = {"meanDiff": None, "meanAbsDiff": None, "maxAbsDiff": None, "maxAbsDiffFrame": None}
    if not pairs:
        return empty
    u = np.array([p[0] for p in pairs])
    r = np.array([p[1] for p in pairs])
    diff = cm[u] - bm[r]
    ok = np.isfinite(diff)
    if not ok.any():
        return empty
    k = int(np.argmax(np.where(ok, np.abs(diff), -np.inf)))
    return {"meanDiff": _num(diff[ok].mean(), nd), "meanAbsDiff": _num(np.abs(diff[ok]).mean(), nd),
            "maxAbsDiff": _num(abs(diff[k]), nd), "maxAbsDiffFrame": int(u[k])}


def similarity_score(pair_dist: np.ndarray) -> float:
    finite = pair_dist[np.isfinite(pair_dist)]
    mean_d = float(finite.mean()) if finite.size else float("inf")
    if not math.isfinite(mean_d):
        return 0.0
    s = 100.0 * math.exp(-max(0.0, mean_d - C.SCORE_D_FLOOR) / C.SCORE_D0)
    return round(max(0.0, min(100.0, s)), 1)


def compare_baseline(cur: PoseSequence, cur_hand: str, cur_series: dict[str, np.ndarray],
                     cur_dir: float, cur_checks: list[dict], base: PoseSequence,
                     base_series: dict[str, np.ndarray], base_dir: float, base_checks: list[dict],
                     camera_view: str, precision: dict[str, int]) -> tuple[dict, dict]:
    """Return (result.baselineComparison, detail.baseline)."""
    ce, be = cur.events, base.events
    bh = base.handedness
    cc = Fe.canonical_body(cur.body, cur_hand, cur_dir)
    bc = Fe.canonical_body(base.body, bh, base_dir)
    al = align(Fe.dtw_features(cc), Fe.dtw_features(bc), ce, be)
    F = cur.frame_count

    def aligned(x: np.ndarray) -> np.ndarray:
        out = np.full((F,) + x.shape[1:], np.nan)
        for u, rs in al.cur_to_base.items():
            out[u] = _nanmean(x[rs], axis=0)
        return out

    # ------------------------------------------------------------ series
    series_out, ts_out = [], []
    for sid in Fe.series_for_view(camera_view):
        if sid not in cur_series or sid not in base_series:
            continue
        unit, conf = Fe.SERIES[sid][0], Fe.SERIES[sid][1][camera_view]
        nd = precision[unit]
        cm, bm = cur_series[sid], base_series[sid]
        keyframes = []
        for ev in C.KEYFRAME_EVENTS:
            cv, bv = _avg_at(cm, ce[ev]), _avg_at(bm, be[ev])
            diff = cv - bv if math.isfinite(cv) and math.isfinite(bv) else float("nan")
            keyframes.append({"event": ev, "current": _num(cv, nd), "baseline": _num(bv, nd),
                              "diff": _num(diff, nd)})
        phases = [{"phase": p, **_phase_stats(cm, bm, al.phase_pairs[p], nd)} for p, _, _ in C.PHASES]
        series_out.append({"seriesId": sid, "unit": unit, "confidence": conf,
                           "keyframes": keyframes, "phases": phases})
        ts_out.append({"seriesId": sid, "values": [_num(v, nd) for v in aligned(bm)]})

    # ------------------------------------------------------------ checks
    bmap = {c["metricId"]: c for c in base_checks}
    checks_out = []
    for c in cur_checks:
        b = bmap.get(c["metricId"])
        if b is None:
            continue
        v, bv = c["value"], b["value"]
        nd = precision[c["unit"]]
        diff = None if v is None or bv is None else round(v - bv, nd)
        checks_out.append({"metricId": c["metricId"], "value": v, "baselineValue": bv, "diff": diff,
                           "verdict": c["verdict"], "baselineVerdict": b["verdict"]})

    # ------------------------------------------------------------ hand path
    ch_pts = (cc[:, C.L_WRIST] + cc[:, C.R_WRIST]) / 2
    bh_pts = (bc[:, C.L_WRIST] + bc[:, C.R_WRIST]) / 2
    hand_phases = []
    for p, _, _ in C.PHASES:
        d = np.array([np.linalg.norm(ch_pts[u] - bh_pts[r]) for u, r in al.phase_pairs[p]])
        d = d[np.isfinite(d)]
        hand_phases.append({"phase": p, "meanDistance": _num(d.mean(), 3) if d.size else None,
                            "maxDistance": _num(d.max(), 3) if d.size else None})

    # ------------------------------------------------------------ overlay (baseline pose in current frame)
    bc_al = aligned(bc)
    base_in_cur = Fe.from_canonical(bc_al, cur_hand, cur_dir)
    px = cur.image * np.array([cur.width, cur.height])
    pelvis = (px[:, C.L_HIP] + px[:, C.R_HIP]) / 2
    overlay: list = []
    for u in range(F):
        if u < ce["ADDRESS"] or u > ce["FINISH"] or not np.isfinite(pelvis[u]).all():
            overlay.append(None)
            continue
        b = base_in_cur[u]
        x = (pelvis[u, 0] + b[:, 0] * cur.scale) / cur.width
        y = (pelvis[u, 1] - b[:, 1] * cur.scale) / cur.height
        overlay.append([_pt(np.array([xx, yy]), 4) for xx, yy in zip(x, y)])

    comp: dict[str, Any] = {"baselineAnalysisId": base.analysis_id}
    if base.created_at:
        comp["baselineCompletedAt"] = base.created_at
    comp.update({
        "orientation": {"baselineHandedness": bh, "mirrored": cur_hand != bh},
        "baselinePoseQuality": {"detectedFrameRatio": round(float(base.detected_ratio), 3),
                                "interpolatedRatio": round(float(base.interpolated_ratio), 3)},
        "similarityScore": similarity_score(al.pair_dist),
        "events": [{"event": ev, "frame": int(ce[ev]), "timeSec": round(float(cur.times[ce[ev]]), 3),
                    "baselineFrame": int(be[ev]), "baselineTimeSec": round(float(base.times[be[ev]]), 3)}
                   for ev in C.EVENTS],
        "phases": [{"phase": p, "current": frame_range(cur, a, b), "baseline": frame_range(base, a, b)}
                   for p, a, b in C.PHASES],
        "baselineTempo": tempo(base),
        "checks": checks_out,
        "series": series_out,
        "handPath": {"confidence": Fe.HAND_PATH_RELIABILITY[camera_view], "phases": hand_phases},
    })
    detail = {
        "baselineAnalysisId": base.analysis_id,
        "video": {"width": base.width, "height": base.height, "fps": round(base.fps, 3),
                  "frameCount": base.frame_count, "durationSec": round(base.duration_sec, 3)},
        "timeSec": [round(float(t), 3) for t in base.times],
        "alignment": {"path": [[int(u), int(r)] for u, r in al.path]},
        "overlay": {"landmarks": overlay},
        "timeSeries": ts_out,
        "handPath": {"startFrame": int(be["ADDRESS"]),
                     "points": [_pt(p, 3) for p in bh_pts[be["ADDRESS"]:be["FINISH"] + 1]]},
    }
    return comp, detail
