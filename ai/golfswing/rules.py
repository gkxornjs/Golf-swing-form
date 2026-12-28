"""Rule-based diagnosis and scoring (pipeline.md 6.1-6.2, swing-metrics.md 2).

Everything rule-specific (which metrics per view, timing, phase, unit, ranges,
confidence, evidence level, feedback, labels, scoring constants) comes from the
catalog JSON (golfswing.catalog). This module only knows *how to read a value*
from the per-frame series (features.compute_series) for a catalog timing:

  AT_EVENT  value = sign * series[event]                       (event +-1 frame mean)
  CHANGE    value = sign * (series[event] - series[baseEvent]) (both +-1 frame mean)
  INTERVAL  time-based metric (TEMPO_RATIO), handled by INTERVAL_MEASURES

``sign`` is +1 except for the metrics in SIGN_FLIP, whose catalog definition is
the negated series (swing-metrics.md 4.2 ``-SHOULDER_TILT[ADDRESS]``, 5.2
``TRAIL_KNEE_FLEX[ADDRESS] - TRAIL_KNEE_FLEX[TOP]``). A catalog metric this module
cannot measure is a programming error (tests check every catalog metric).
"""

from __future__ import annotations

import math
import warnings as _warnings
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from golfswing import constants as C
from golfswing import features as Fe
from golfswing.catalog import SCORED_VERDICTS, VERDICTS, Catalog

SIGN_FLIP = {"SHOULDER_TILT_ADDRESS", "TRAIL_KNEE_EXTENSION_TOP"}
CONF_STEPS = ["HIGH", "MEDIUM", "LOW"]


def round_half_up(x: float, nd: int = 0) -> float | int:
    """Round half up (swing-metrics.md 2.5.5). Integer result for nd = 0."""
    q = 10 ** nd
    r = math.floor(x * q + 0.5 + 1e-9) / q
    return int(r) if nd == 0 else round(r, nd)


def _tempo_ratio(times: np.ndarray, events: dict[str, int]) -> float:
    back = float(times[events["TOP"]] - times[events["ADDRESS"]])
    down = float(times[events["IMPACT"]] - times[events["TOP"]])
    return back / down if down > 0 else float("nan")


INTERVAL_MEASURES: dict[str, Callable[[np.ndarray, dict[str, int]], float]] = {
    "TEMPO_RATIO": _tempo_ratio,
}


def can_measure(metric: dict[str, Any]) -> bool:
    kind = metric["timing"]["kind"]
    if kind == "INTERVAL":
        return metric["metricId"] in INTERVAL_MEASURES
    return metric.get("seriesId") in Fe.SERIES


def _nanmean(x: np.ndarray) -> float:
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore", RuntimeWarning)
        return float(np.nanmean(x)) if x.size else float("nan")


def _window(i: int, n: int) -> slice:
    return slice(max(0, i - 1), min(n, i + 2))


@dataclass
class SwingInput:
    """What the rules need from one swing (current or baseline)."""
    times: np.ndarray
    events: dict[str, int]
    visibility: np.ndarray            # (F, 13)
    series: dict[str, np.ndarray]     # seriesId -> (F,)
    handedness: str
    warnings: list[str] = field(default_factory=list)


def measure(metric: dict[str, Any], sw: SwingInput) -> tuple[float | None, list[int]]:
    """Raw (unrounded) value and the frames it was read from. None = not measurable."""
    t = metric["timing"]
    n = len(sw.times)
    ev = sw.events
    if t["kind"] == "INTERVAL":
        fn = INTERVAL_MEASURES[metric["metricId"]]
        v = fn(sw.times, ev)
        return (v if math.isfinite(v) else None), []
    sid = metric["seriesId"]
    if sid not in sw.series:
        return None, []
    x = sw.series[sid]
    sign = -1.0 if metric["metricId"] in SIGN_FLIP else 1.0
    w = _window(ev[t["event"]], n)
    frames = list(range(w.start, w.stop))
    v_ev = _nanmean(x[w])
    if t["kind"] == "AT_EVENT":
        v = sign * v_ev
    elif t["kind"] == "CHANGE":
        wb = _window(ev[t["baseEvent"]], n)
        frames += list(range(wb.start, wb.stop))
        v = sign * (v_ev - _nanmean(x[wb]))
    else:  # pragma: no cover - catalog schema only allows the three kinds
        raise ValueError(f"unknown timing kind {t['kind']}")
    return (float(v) if math.isfinite(v) else None), frames


def _lower(conf: str, steps: int = 1) -> str:
    return CONF_STEPS[min(len(CONF_STEPS) - 1, CONF_STEPS.index(conf) + steps)]


def adjusted_confidence(metric: dict[str, Any], sw: SwingInput, frames: list[int]) -> tuple[str, bool, bool]:
    """swing-metrics.md 2.3. Returns (confidence, force_info, force_unavailable)."""
    conf = metric["confidence"]
    t = metric["timing"]
    steps = 0
    if frames and metric.get("seriesId"):
        joints = Fe.series_joints(metric["seriesId"], sw.handedness)
        if (sw.visibility[np.ix_(sorted(set(frames)), joints)] < C.VISIBILITY_THRESHOLD).any():
            steps += 1
    warns = set(sw.warnings)
    if "IMPACT_UNCERTAIN" in warns and (t["event"] == "IMPACT" or metric["metricId"] == "TEMPO_RATIO"):
        steps += 1
    if "ADDRESS_NOT_STABLE" in warns and (
            t["event"] == "ADDRESS" or (t["kind"] == "CHANGE" and t.get("baseEvent") == "ADDRESS")):
        steps += 1
    force_unavailable = "FINISH_NOT_CAPTURED" in warns and t["event"] == "FINISH"
    force_info = "FPS_METADATA_SUSPECT" in warns and metric["metricId"] == "TEMPO_RATIO"
    return _lower(conf, steps), force_info, force_unavailable


def deviation_ratio(v: float, band: dict[str, Any]) -> tuple[str | None, float]:
    g, c = band["good"], band["caution"]
    if v < g["min"]:
        return "BELOW", (g["min"] - v) / (g["min"] - c["min"])
    if v > g["max"]:
        return "ABOVE", (v - g["max"]) / (c["max"] - g["max"])
    return None, 0.0


def rule_score(d: float, evidence: str, scoring: dict[str, Any], verdict: str) -> int:
    """swing-metrics.md 2.5.1 (constants from catalog scoring.ruleScore)."""
    rs = scoring["ruleScore"]
    good, edge, floor, zero = rs["good"], rs["cautionEdge"], rs["floor"], rs["zeroAtDeviation"]
    if d == 0:
        s = good
    elif d <= 1:
        s = good - (good - edge) * d
    else:
        s = max(floor, edge - (edge - floor) * (d - 1) / (zero - 1))
    if evidence == "C":
        s = max(s, rs["evidenceCFloor"])
    s = round_half_up(s)
    if verdict == "CAUTION":
        s = min(s, good - 1)
    elif verdict == "NEEDS_WORK":
        s = min(s, edge - 1)
    return int(s)


def judge(metric: dict[str, Any], value: float | None, club_type: str, cat: Catalog,
          confidence: str, force_info: bool = False) -> dict[str, Any]:
    """Verdict, deviation, range and score for an already-rounded value."""
    basis = cat.club_basis(metric, club_type)
    band = metric["range"][basis] if basis else None
    out: dict[str, Any] = {"range": None if band is None else
                           {"good": dict(band["good"]), "caution": dict(band["caution"]), "clubBasis": basis}}
    d = 0.0
    if value is None:
        verdict, dev = "UNAVAILABLE", None
    else:
        dev, d = deviation_ratio(value, band) if band else (None, 0.0)
        if confidence == "LOW" or band is None or metric["rangeUsage"] != "VERDICT" or force_info:
            verdict = "INFO"
        else:
            g, c = band["good"], band["caution"]
            if g["min"] <= value <= g["max"]:
                verdict = "GOOD"
            elif c["min"] <= value <= c["max"]:
                verdict = "CAUTION"
            else:
                verdict = "NEEDS_WORK"
            if metric["evidenceLevel"] == "C" and verdict == "NEEDS_WORK":
                verdict = "CAUTION"
    out.update(verdict=verdict, deviation=dev, d=d)
    sc = cat.scoring
    if verdict in SCORED_VERDICTS:
        s = rule_score(d, metric["evidenceLevel"], sc, verdict)
        w = sc["ruleWeight"]["confidence"][confidence] * sc["ruleWeight"]["evidence"][metric["evidenceLevel"]]
        out.update(score=s, deduction=100 - s, weight=round(w, 2))
    else:
        out.update(score=None, deduction=None, weight=None)
    return out


def feedback_text(metric: dict[str, Any], verdict: str, deviation: str | None, cat: Catalog) -> str:
    fb = metric["feedback"]
    if verdict == "UNAVAILABLE":
        # the catalog has no per-metric "unavailable" text; use the catalog's generic one
        return cat.scoring["phaseUnavailableReasons"]["UNAVAILABLE"]
    if metric.get("range") is None and deviation is None:
        return fb.get("NO_RANGE") or fb.get("GOOD") or next(iter(fb.values()))
    key = deviation or "GOOD"
    return fb.get(key) or fb.get("NO_RANGE") or next(iter(fb.values()))


def make_check(metric: dict[str, Any], value: float | None, frame: int | None, club_type: str,
               cat: Catalog, confidence: str | None = None, force_info: bool = False) -> dict[str, Any]:
    """One checks[] item from an already-rounded value (key order as in the contract example)."""
    conf = confidence or metric["confidence"]
    j = judge(metric, value, club_type, cat, conf, force_info)
    c: dict[str, Any] = {"metricId": metric["metricId"], "label": metric["label"], "phaseId": metric["phaseId"]}
    if metric.get("seriesId"):
        c["seriesId"] = metric["seriesId"]
    c.update({
        "timing": dict(metric["timing"]),
        "frame": None if frame is None else int(frame),
        "value": value,
        "unit": metric["unit"],
        "range": j["range"],
        "verdict": j["verdict"],
        "verdictLabel": cat.verdict_label(j["verdict"]),
        "score": j["score"],
        "deduction": j["deduction"],
        "weight": j["weight"],
        "deviation": j["deviation"],
        "confidence": conf,
        "evidenceLevel": metric["evidenceLevel"],
        "feedback": feedback_text(metric, j["verdict"], j["deviation"], cat),
        "sourceIds": list(metric["sourceIds"]),
    })
    return c


def evaluate_checks(sw: SwingInput, camera_view: str, club_type: str, cat: Catalog) -> list[dict[str, Any]]:
    """checks[] in catalog order for the metrics of ``camera_view`` (pipeline.md 6.1)."""
    checks: list[dict[str, Any]] = []
    for m in cat.metrics_for_view(camera_view):
        if not can_measure(m):
            raise ValueError(f"catalog metric {m['metricId']} has no measurement implementation")
        raw, frames = measure(m, sw)
        conf, force_info, force_unavail = adjusted_confidence(m, sw, frames)
        value = None if (raw is None or force_unavail) else round_half_up(raw, cat.value_precision(m["unit"]))
        checks.append(make_check(m, value, sw.events[m["timing"]["event"]], club_type, cat, conf, force_info))
    return checks


def summarize(checks: list[dict[str, Any]], cat: Catalog) -> dict[str, Any]:
    """summary (pipeline.md 6.2, swing-metrics.md 2.4-2.5)."""
    sc = cat.scoring
    counts = {k: 0 for k in VERDICTS}
    for c in checks:
        counts[c["verdict"]] += 1
    order = {c["metricId"]: i for i, c in enumerate(checks)}
    phase_scores = []
    for p in cat.phases:
        pid = p["phaseId"]
        in_cat = [m for m in cat.metrics if m["phaseId"] == pid]
        in_res = [c for c in checks if c["phaseId"] == pid]
        scored = [c for c in in_res if c["score"] is not None]
        item: dict[str, Any] = {
            "phaseId": pid, "label": p["label"], "score": None, "weight": p["weight"],
            "effectiveWeight": None, "ruleCount": len(in_res), "scoredRuleCount": len(scored),
            "unavailableReason": None, "unavailableMessage": None, "deductions": []}
        if scored:
            sw = sum(c["weight"] for c in scored)
            item["score"] = round_half_up(sum(c["weight"] * c["score"] for c in scored) / sw)
            ded = [{"metricId": c["metricId"], "label": c["label"], "verdict": c["verdict"],
                    "verdictLabel": c["verdictLabel"], "score": c["score"], "deduction": c["deduction"],
                    "weight": c["weight"], "phaseDeduction": round_half_up(c["weight"] / sw * c["deduction"], 1)}
                   for c in scored]
            ded.sort(key=lambda x: (-x["phaseDeduction"], -x["deduction"], order[x["metricId"]]))
            item["deductions"] = ded
        else:
            if not in_cat:
                code = "NOT_MEASURED"
            elif not in_res:
                code = "NO_METRIC_FOR_VIEW"
            elif all(c["verdict"] == "INFO" for c in in_res):
                code = "INFO_ONLY"
            else:
                code = "UNAVAILABLE"
            item["unavailableReason"] = code
            item["unavailableMessage"] = sc["phaseUnavailableReasons"].get(code) or p["unmeasuredReason"]
        phase_scores.append(item)

    scored_rules = [c for c in checks if c["score"] is not None]
    have = [p for p in phase_scores if p["score"] is not None]
    cover = sum(p["weight"] for p in have)
    overall, reason = None, None
    if len(scored_rules) < sc["overall"]["minScoredRules"]:
        reason = "TOO_FEW_SCORED_RULES"
    elif cover < sc["overall"]["minPhaseWeightCoverage"]:
        reason = "LOW_PHASE_COVERAGE"
    else:
        overall = round_half_up(sum(p["weight"] * p["score"] for p in have) / cover)
        for p in have:
            p["effectiveWeight"] = round_half_up(100 * p["weight"] / cover, 1)

    cands = [c for c in checks if c["verdict"] in ("NEEDS_WORK", "CAUTION")]
    cands.sort(key=lambda c: (-c["deduction"], -c["weight"], order[c["metricId"]]))
    tops = [{"metricId": c["metricId"], "phaseId": c["phaseId"], "label": c["label"], "verdict": c["verdict"],
             "verdictLabel": c["verdictLabel"], "score": c["score"], "deduction": c["deduction"],
             "feedback": c["feedback"]} for c in cands[:3]]
    return {"overallScore": overall, "overallUnavailableReason": reason,
            "overallUnavailableMessage": sc["overallUnavailableReasons"][reason] if reason else None,
            "verdictCounts": counts, "phaseScores": phase_scores, "topImprovements": tops}


# --------------------------------------------------------------------------- overlays

def check_overlays(checks: list[dict[str, Any]], image: np.ndarray, width: int, height: int,
                   scale: float, events: dict[str, int], handedness: str) -> list[dict[str, Any]]:
    """detail.checkOverlays (optional): base line + measured point/line per check, image-normalized."""
    s = Fe.sides(handedness)
    n = len(image)
    wh = np.array([width, height], dtype=float)

    def at(joints: list[int], ev: str) -> np.ndarray:
        w = _window(events[ev], n)
        with _warnings.catch_warnings():
            _warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanmean(np.nanmean(image[w][:, joints], axis=1), axis=0)

    half = 0.6 * scale  # line half-length in pixels

    def vline(p: np.ndarray) -> list:
        return [[p[0], p[1] - half / height], [p[0], p[1] + half / height]]

    def hline(p: np.ndarray) -> list:
        return [[p[0] - half / width, p[1]], [p[0] + half / width, p[1]]]

    pelvis, shoulders, nose = [C.L_HIP, C.R_HIP], [C.L_SHOULDER, C.R_SHOULDER], [C.NOSE]
    out = []
    for c in checks:
        if c["value"] is None or c.get("seriesId") is None:
            continue
        sid, t = c["seriesId"], c["timing"]
        ev = t["event"]
        shapes: list[tuple[str, str, list]] = []
        if sid in ("PELVIS_SWAY", "PELVIS_THRUST", "HEAD_SWAY", "HEAD_LIFT") and t["kind"] == "CHANGE":
            joints = nose if sid.startswith("HEAD") else pelvis
            base, meas = at(joints, t["baseEvent"]), at(joints, ev)
            shapes = [("LINE", "BASE", hline(base) if sid == "HEAD_LIFT" else vline(base)),
                      ("POINT", "MEASURED", [list(meas)])]
        elif sid == "PELVIS_STANCE_POSITION":
            shapes = [("LINE", "BASE", [list(at([s.ankle[1]], ev)), list(at([s.ankle[0]], ev))]),
                      ("POINT", "MEASURED", [list(at(pelvis, ev))])]
        elif sid in ("SPINE_SIDE_BEND", "SPINE_FORWARD_BEND") and t["kind"] == "AT_EVENT":
            pv, sh = at(pelvis, ev), at(shoulders, ev)
            up = pv - np.array([0.0, np.linalg.norm((sh - pv) * wh) / height])
            shapes = [("LINE", "BASE", [list(pv), list(up)]), ("LINE", "MEASURED", [list(pv), list(sh)])]
        elif sid == "SHOULDER_TILT" and t["kind"] == "AT_EVENT":
            lead, trail = at([s.shoulder[0]], ev), at([s.shoulder[1]], ev)
            shapes = [("LINE", "BASE", [list(trail), [lead[0], trail[1]]]),
                      ("LINE", "MEASURED", [list(trail), list(lead)])]
        pts_ok = shapes and all(np.isfinite(np.asarray(pts, dtype=float)).all() for _, _, pts in shapes)
        if not pts_ok:
            continue
        out.append({"metricId": c["metricId"], "frame": int(c["frame"]),
                    "shapes": [{"kind": k, "role": r,
                                "points": [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in pts]}
                               for k, r, pts in shapes]})
    return out
