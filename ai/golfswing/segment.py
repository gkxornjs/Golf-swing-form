"""Swing event detection (pipeline.md section 5) with multi-swing selection.

The design heuristic assumes one swing per video. Real inputs can contain
waggles, practice swings or (for drill clips) several swings in a row, so this
module first finds every (TOP, IMPACT) pair, builds full event sets for each
candidate, rejects implausible ones, and picks the "most complete" swing by a
score in [0, 1] (weights in SCORE_WEIGHTS):

  0.30 * top height     (hand rise ADDRESS->TOP, full swing ~1.6 torso lengths)
  0.15 * follow-through (hand rise IMPACT->FINISH)
  0.15 * relative peak downswing hand speed (vs. the fastest candidate)
  0.10 * tempo plausibility (backswing/downswing ratio in [2, 5])
  0.10 * stable address
  0.10 * start captured (ADDRESS at least 0.3 s after the clip/cut start)
  0.10 * mean visibility of core joints within ADDRESS..FINISH

Hard cuts (looped shorts) split the sequence into shots; a candidate never
spans a cut.

If the best score is below MIN_CONFIDENCE the swing is rejected and the caller
should fall back to a manual window (``--start/--end``) or manual events.

All signals are in body coordinates (torso lengths, y up).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from golfswing import constants as C
from golfswing.errors import AnalysisError
from golfswing.normalize import fill_for_signal, hand_mid

MIN_CONFIDENCE = 0.35
TOP_PROMINENCE = 0.4          # torso lengths: hand must rise at least this much
ADDRESS_RADIUS = 0.10         # torso lengths: "left the rest position"
IMPACT_HEIGHT_MARGIN = 0.15   # torso lengths above address hand height (minimum)
IMPACT_RISE_FRACTION = 0.25   # ... or this share of the ADDRESS->TOP hand rise
FINISH_RISE_FRACTION = 0.5    # follow-through peak must rise this share of the backswing rise
FINISH_HIGH_FRACTION = 0.35   # finish pose: hands at least this share of the backswing rise above impact
FINISH_SLOW_FRACTION = 0.15   # finish pose: hand speed below this share of the downswing peak ...
FINISH_HOLD_SEC = 0.2         # ... for this long
FINISH_SEARCH_SEC = 0.6       # fallback: slowest high-hands frame this long after the follow-through peak
TOP_PLATEAU = 0.03            # torso lengths: frames this close to the max height are "the top"
STILL_SPEED = 1.0             # torso lengths / s
FULL_TOP_RISE = 1.6
MIN_PRE_ADDRESS_SEC = 0.3     # an address closer than this to a clip/cut start = swing joined mid-way

# candidate score weights (sum 1.0)
SCORE_WEIGHTS = {
    "topHeight": 0.30,
    "followThrough": 0.15,
    "speed": 0.15,
    "tempo": 0.10,
    "stableAddress": 0.10,
    "startCaptured": 0.10,
    "visibility": 0.10,
}
FULL_FOLLOW_RISE = 1.4

WARNING_MESSAGES = {
    "ADDRESS_NOT_STABLE": "어드레스 정지 자세를 찾지 못해 스윙 시작 시점이 부정확할 수 있습니다.",
    "IMPACT_UNCERTAIN": "임팩트 시점 추정의 신뢰도가 낮습니다.",
    "FINISH_NOT_CAPTURED": "영상이 피니시 전에 끝나 팔로스루 비교가 부정확할 수 있습니다.",
}


@dataclass
class Candidate:
    top: int
    events: dict[str, int] | None = None
    valid: bool = False
    reason: str = ""
    score: float = 0.0
    parts: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self, times: np.ndarray) -> dict:
        d = {"top": self.top, "topTimeSec": round(float(times[self.top]), 3),
             "valid": self.valid, "score": round(self.score, 3)}
        if self.events:
            d["events"] = dict(self.events)
            d["windowSec"] = [round(float(times[self.events["ADDRESS"]]), 3),
                              round(float(times[self.events["FINISH"]]), 3)]
        if self.reason:
            d["reason"] = self.reason
        if self.parts:
            d["parts"] = {k: round(v, 3) for k, v in self.parts.items()}
        if self.warnings:
            d["warnings"] = list(self.warnings)
        return d


@dataclass
class Segmentation:
    events: dict[str, int]
    source: str  # AUTO | MANUAL
    warnings: list[str]
    confidence: float
    candidates: list[Candidate]

    def report(self, times: np.ndarray) -> dict:
        return {
            "source": self.source,
            "events": dict(self.events),
            "eventTimesSec": {k: round(float(times[v]), 3) for k, v in self.events.items()},
            "confidence": round(self.confidence, 3),
            "warnings": list(self.warnings),
            "candidates": [c.as_dict(times) for c in self.candidates],
        }


# --------------------------------------------------------------------------- signals

def hand_signals(body: np.ndarray, times: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Hand midpoint (gap-filled), hand speed (torso lengths/s) and fps."""
    # fill each wrist on its own before averaging: switching between "both wrists"
    # and "one wrist" when one is occluded would create a fake jump in the signal
    wrists = fill_for_signal(body[:, [C.L_WRIST, C.R_WRIST]])
    H = hand_mid(np.concatenate([np.full((len(body), 5, 2), np.nan), wrists,
                                 np.full((len(body), 6, 2), np.nan)], axis=1))
    if not np.isfinite(H).all():
        raise AnalysisError("SWING_NOT_DETECTED", detail={"reason": "no wrist data"})
    dt = np.diff(times)
    fps = float(1.0 / np.median(dt)) if len(dt) else C.TARGET_FPS
    dt = np.where(dt > 0, dt, 1.0 / fps)
    v = np.empty(len(H))
    v[1:] = np.linalg.norm(np.diff(H, axis=0), axis=1) / dt
    v[0] = v[1] if len(v) > 1 else 0.0
    return H, v, fps


def _local_maxima(y: np.ndarray, k: int) -> list[int]:
    n = len(y)
    out: list[int] = []
    for i in range(n):
        lo, hi = max(0, i - k), min(n, i + k + 1)
        if y[i] >= y[lo:hi].max() and (not out or i - out[-1] > k):
            out.append(i)
    return out


# --------------------------------------------------------------------------- events

def _find_address(H: np.ndarray, v: np.ndarray, lo: int, top: int, fps: float) -> int:
    """Last frame before TOP that is still within ADDRESS_RADIUS of the rest position.

    The rest position starts as the lowest hand point in [lo, top) and is refined
    once as the median of the near-rest frames in the preceding 0.5 s.
    """
    hy = H[:, 1]
    low = lo + int(np.argmin(hy[lo:top]))
    rest = H[low]
    addr = low
    back = max(2, int(round(C.ADDRESS_SCALE_WINDOW_SEC * fps)))
    for _ in range(2):
        d = np.linalg.norm(H[low:top] - rest, axis=1)
        near = np.flatnonzero(d < ADDRESS_RADIUS)
        addr = low + int(near[-1]) if near.size else low
        win = H[max(lo, addr - back):addr + 1]
        close = win[np.linalg.norm(win - rest, axis=1) < ADDRESS_RADIUS]
        if len(close):
            rest = np.median(close, axis=0)
    # step back to where the motion actually starts (bounded for continuous drills)
    j = addr
    limit = max(1, int(round(0.3 * fps)))
    while j > lo and addr - j < limit and v[j] > 0.5 * STILL_SPEED and v[j - 1] <= v[j]:
        j -= 1
    return j


def _find_impact(H: np.ndarray, top: int, addr: int, fps: float, n: int) -> int | None:
    """First frame after TOP where the hands are back near address height, refined to
    the frame (+-3) closest to the address hand position.

    "Near" = within max(0.15, 0.25 * hand rise) torso lengths: at impact the hands
    are usually a bit higher and more forward than at address (shaft lean, hip
    turn), e.g. +0.24 torso lengths in the pro sample, so a fixed 0.15 is too tight.
    """
    hy = H[:, 1]
    limit = min(n - 1, top + int(round(C.DOWNSWING_SEC_RANGE[1] * fps)) + 3)
    rise = hy[top] - hy[addr]
    target = hy[addr] + max(IMPACT_HEIGHT_MARGIN, IMPACT_RISE_FRACTION * rise)
    below = np.flatnonzero(hy[top + 1:limit + 1] <= target)
    if below.size == 0:
        return None
    j = top + 1 + int(below[0])
    lo, hi = max(top + 1, j - 3), min(n - 1, j + 3)
    d = np.linalg.norm(H[lo:hi + 1] - H[addr], axis=1)
    return lo + int(np.argmin(d))


def _find_finish(H: np.ndarray, v: np.ndarray, top: int, impact: int, fps: float,
                 addr: int | None = None) -> tuple[int, bool]:
    """Returns (finish, captured): the start of the finish *pose* = hands high and slow.

    1. settle: within the first hands-high stretch after IMPACT (hands at least
       FINISH_HIGH_FRACTION of the ADDRESS->TOP hand rise above the impact height), the
       first frame from which the hand speed stays below FINISH_SLOW_FRACTION of the
       downswing peak for FINISH_HOLD_SEC (or until the clip ends, at least 3 frames).
    2. no settle (continuous drills, arms dropped right away): within
       FINISH_SEARCH_SEC after the first follow-through height peak, the slowest
       frame that still has the hands high; else that peak.
    3. neither: last frame, captured = False (FINISH_NOT_CAPTURED).

    Phase-2 v0.3 used min(settle, follow-through peak), which picked the peak where the
    hands swing through overhead (user clip: 0.2 s after impact, pelvis stance 0.87
    instead of ~1.0 once the golfer holds the finish 0.5 s after impact).
    """
    n = len(H)
    hy = H[:, 1]
    vpk = float(v[top:min(n, impact + 4)].max())
    rise = hy[top] - hy[addr] if addr is not None else 0.6
    high = hy >= hy[impact] + max(0.3, FINISH_HIGH_FRACTION * rise)
    slow = v < FINISH_SLOW_FRACTION * vpk
    hold = max(2, int(round(FINISH_HOLD_SEC * fps)))
    # only the first hands-high stretch after impact (the follow-through/finish); in a
    # continuous drill the next backswing top is also "high and slow" but comes after the
    # hands have dropped again
    run = np.flatnonzero(high[impact + 1:])
    if run.size:
        r0 = impact + 1 + int(run[0])
        r1 = r0
        while r1 + 1 < n and high[r1 + 1]:
            r1 += 1
        for f in range(r0, r1 + 1):
            end = min(r1 + 1, f + hold)
            if (end - f == hold or (end == n and end - f >= 3)) and slow[f:end].all():
                return f, True
    # follow-through peak (continuous drills never settle)
    k = max(2, int(round(0.1 * fps)))
    min_follow = max(0.3, FINISH_RISE_FRACTION * rise)
    peak = None
    for f in range(impact + 1, n - 1):
        lo, hi = max(impact + 1, f - k), min(n, f + k + 1)
        if hi - f <= k:  # need look-ahead to call it a peak
            break
        if hy[f] >= hy[lo:hi].max() and hy[f] - hy[impact] > min_follow:
            peak = f
            break
    if peak is None:
        return n - 1, False
    last = min(n, peak + int(round(FINISH_SEARCH_SEC * fps)) + 1)
    cand = [f for f in range(peak, last) if high[f]]
    if cand:
        return min(cand, key=lambda f: (v[f], f)), True
    return peak, True


def _ordered(ev: dict[str, int]) -> bool:
    return (ev["ADDRESS"] < ev["TAKEAWAY_END"] < ev["TOP"] < ev["IMPACT"] <= ev["FINISH"])


def validate_events(events: dict[str, int], times: np.ndarray,
                    check_durations: bool = True) -> None:
    missing = [e for e in C.EVENTS if e not in events]
    if missing:
        raise AnalysisError("SWING_NOT_DETECTED", detail={"missingEvents": ",".join(missing)})
    n = len(times)
    if any(not (0 <= int(events[e]) < n) for e in C.EVENTS) or not _ordered(events):
        raise AnalysisError("SWING_NOT_DETECTED", detail={"reason": "event order"})
    if check_durations:
        back = times[events["TOP"]] - times[events["ADDRESS"]]
        down = times[events["IMPACT"]] - times[events["TOP"]]
        if not (C.BACKSWING_SEC_RANGE[0] <= back <= C.BACKSWING_SEC_RANGE[1]):
            raise AnalysisError("SWING_NOT_DETECTED", detail={"backswingSec": round(float(back), 3)})
        if not (C.DOWNSWING_SEC_RANGE[0] <= down <= C.DOWNSWING_SEC_RANGE[1]):
            raise AnalysisError("SWING_NOT_DETECTED", detail={"downswingSec": round(float(down), 3)})


def assess_events(body: np.ndarray, times: np.ndarray, events: dict[str, int]) -> list[str]:
    """Quality warnings for a given event set (re-computable from a stored pose.json)."""
    H, v, fps = hand_signals(body, times)
    return assess_events_from_signals(H, v, fps, times, events)


def target_direction(body: np.ndarray, handedness: str) -> float:
    """+1 if the target is toward image +x (FACE_ON: trail shoulder -> lead shoulder)."""
    lead, trail = (C.L_SHOULDER, C.R_SHOULDER) if handedness == "RIGHT" else (C.R_SHOULDER, C.L_SHOULDER)
    d = body[:, lead, 0] - body[:, trail, 0]
    d = d[np.isfinite(d)]
    if d.size == 0:
        return 1.0
    return 1.0 if float(np.median(d)) >= 0 else -1.0


def _refine_top(H: np.ndarray, v: np.ndarray, top: int, min_idx: int = 0) -> int:
    """Within the height plateau around the peak, the frame with the lowest hand
    speed (= the transition), as pipeline.md 5 specifies for equal heights."""
    hy = H[:, 1]
    lo = hi = top
    while lo > min_idx and hy[lo - 1] >= hy[top] - TOP_PLATEAU:
        lo -= 1
    while hi < len(hy) - 1 and hy[hi + 1] >= hy[top] - TOP_PLATEAU:
        hi += 1
    return lo + int(np.argmin(v[lo:hi + 1]))


def _is_backswing_top(H, v, fps, top, side_info) -> tuple[bool, str]:
    """Reject follow-through peaks that look like tops."""
    if side_info is not None:
        sh_x, direction = side_info
        lateral = (H[top, 0] - sh_x[top]) * direction
        if lateral > 0.25:
            return False, f"hands on lead side ({lateral:.2f}) - follow-through peak"
        return True, ""
    k = max(2, int(round(0.3 * fps)))
    before = v[max(0, top - k):top].mean() if top > 0 else 0.0
    after = v[top + 1:top + 1 + k].mean() if top + 1 < len(v) else 0.0
    if after <= before:
        return False, "hands slow down after peak - follow-through peak"
    return True, ""


def _build_candidate(H, v, fps, times, top, lo, vis, side_info=None) -> Candidate:
    n = len(H)
    hy = H[:, 1]
    c = Candidate(top=top)
    if top - lo < 3:
        c.reason = "no frames before top"
        return c
    ok, why = _is_backswing_top(H, v, fps, top, side_info)
    if not ok:
        c.reason = why
        return c
    top = _refine_top(H, v, top, lo + 3)
    c.top = top
    addr = _find_address(H, v, lo, top, fps)
    rise = hy[top] - hy[addr]
    if rise < TOP_PROMINENCE:
        c.reason = f"top too low ({rise:.2f})"
        return c
    thr = hy[addr] + 0.4 * rise
    tk = np.flatnonzero(hy[addr + 1:top] > thr)
    if tk.size == 0:
        c.reason = "no takeaway frame"
        return c
    takeaway = addr + 1 + int(tk[0])
    impact = _find_impact(H, top, addr, fps, n)
    if impact is None:
        c.reason = "hands did not return to address height"
        return c
    finish, _ = _find_finish(H, v, top, impact, fps, addr)
    finish = max(finish, impact)
    ev = {"ADDRESS": addr, "TAKEAWAY_END": takeaway, "TOP": top,
          "IMPACT": impact, "FINISH": finish}
    c.events = ev
    try:
        validate_events(ev, times)
    except AnalysisError as e:
        c.reason = "; ".join(f"{k}={v}" for k, v in e.detail.items()) or e.code
        return c
    c.valid = True
    back = times[top] - times[addr]
    down = max(1e-6, times[impact] - times[top])
    ratio = back / down
    c.warnings = assess_events_from_signals(H, v, fps, times, ev)
    tempo = 1.0 if 2.0 <= ratio <= 5.0 else float(np.exp(-min(abs(ratio - 2.0), abs(ratio - 5.0))))
    vis_score = 1.0
    if vis is not None:
        vis_score = float(np.nanmean(vis[addr:finish + 1][:, C.CORE_JOINTS]))
    c.parts = {
        "topHeight": float(np.clip(rise / FULL_TOP_RISE, 0, 1)),
        "followThrough": float(np.clip((hy[finish] - hy[impact]) / FULL_FOLLOW_RISE, 0, 1)),
        "speed": float(v[top:impact + 1].max()),  # normalized later
        "tempo": tempo,
        "stableAddress": 0.5 if "ADDRESS_NOT_STABLE" in c.warnings else 1.0,
        "visibility": vis_score,
    }
    return c


def assess_events_from_signals(H, v, fps, times, events) -> list[str]:
    a, t, i, f = events["ADDRESS"], events["TOP"], events["IMPACT"], events["FINISH"]
    warns = []
    still_n = max(2, int(round(0.3 * fps)))
    pre = v[max(1, a - still_n + 1):a + 1]
    if a < still_n or np.quantile(pre, 0.8) > STILL_SPEED:
        warns.append("ADDRESS_NOT_STABLE")
    window = v[a:f + 1]
    near = v[max(t, i - 2):min(len(v), i + 3)]
    if window.size and near.size and near.max() < np.quantile(window, 0.8):
        warns.append("IMPACT_UNCERTAIN")
    if f >= len(times) - 1:
        hold = max(2, int(round(0.2 * fps)))
        vpk = v[t:i + 4].max()
        if not (v[max(i + 1, f - hold + 1):f + 1] < 0.1 * vpk).all():
            warns.append("FINISH_NOT_CAPTURED")
    return warns


def detect_swing(body: np.ndarray, times: np.ndarray, vis: np.ndarray | None = None, *,
                 handedness: str = "RIGHT", camera_view: str = "FACE_ON",
                 cuts: list[int] | None = None,
                 min_confidence: float = MIN_CONFIDENCE) -> Segmentation:
    """Find all swing candidates and choose the most complete one.

    FACE_ON: a TOP must have the hands on the trail side of the shoulder centre
    (rejects follow-through peaks). DOWN_THE_LINE: the hands must speed up after
    the peak (downswing) instead of slowing down.
    ``cuts``: first frame of each new shot after a hard cut (looped shorts, edits).
    A swing candidate never spans a cut.
    """
    times = np.asarray(times, dtype=float)
    n = len(times)
    if n < 10:
        raise AnalysisError("SWING_NOT_DETECTED", detail={"frames": n})
    from golfswing.normalize import segment_bounds

    H_all, v_all, fps = hand_signals(body, times)
    for c in cuts or []:
        if 0 < c < n:
            v_all[c] = 0.0  # the jump across a cut is not hand motion
    k = max(2, int(round(0.15 * fps)))
    lookback = int(round((C.BACKSWING_SEC_RANGE[1] + 0.5) * fps))
    direction = target_direction(body, handedness)
    cands: list[Candidate] = []
    min_start = max(2, int(round(MIN_PRE_ADDRESS_SEC * fps)))
    for s0, s1 in segment_bounds(n, cuts):
        if s1 - s0 < 10:
            continue
        H, v, t = H_all[s0:s1], v_all[s0:s1], times[s0:s1]
        vs = vis[s0:s1] if vis is not None else None
        side_info = None
        if camera_view == "FACE_ON":
            sh_x = fill_for_signal((body[s0:s1, C.L_SHOULDER, 0] + body[s0:s1, C.R_SHOULDER, 0]) / 2.0)
            side_info = (sh_x, direction)
        prev_top = 0
        for top in _local_maxima(H[:, 1], k):
            lo = max(prev_top, top - lookback, 0)
            c = _build_candidate(H, v, fps, t, top, lo, vs, side_info)
            prev_top = top  # any peak (incl. follow-through) bounds the next address search
            if c.valid and c.events is not None:
                c.parts["startCaptured"] = 1.0 if c.events["ADDRESS"] >= min_start else 0.0
                if c.parts["startCaptured"] == 0.0 and "ADDRESS_NOT_STABLE" not in c.warnings:
                    c.warnings.append("ADDRESS_NOT_STABLE")
            c.top += s0
            if c.events:
                c.events = {e: f + s0 for e, f in c.events.items()}
            cands.append(c)
    valid = [c for c in cands if c.valid]
    if not valid:
        raise AnalysisError("SWING_NOT_DETECTED",
                            detail={"candidates": len(cands),
                                    "reasons": " | ".join(c.reason for c in cands)[:300]})
    vmax = max(c.parts["speed"] for c in valid)
    for c in valid:
        c.parts["speed"] = c.parts["speed"] / vmax if vmax > 0 else 0.0
        p = c.parts
        c.score = sum(SCORE_WEIGHTS[name] * p[name] for name in SCORE_WEIGHTS)
    best = max(valid, key=lambda c: c.score)
    if best.score < min_confidence:
        raise AnalysisError("SWING_NOT_DETECTED",
                            detail={"bestScore": round(best.score, 3),
                                    "minConfidence": min_confidence})
    assert best.events is not None
    return Segmentation(events=dict(best.events), source="AUTO", warnings=list(best.warnings),
                        confidence=best.score, candidates=cands)


def manual_segmentation(body: np.ndarray, times: np.ndarray, events: dict[str, int]) -> Segmentation:
    ev = {k: int(events[k]) for k in C.EVENTS if k in events}
    validate_events(ev, np.asarray(times, dtype=float), check_durations=False)
    warns = assess_events(body, np.asarray(times, dtype=float), ev)
    return Segmentation(events=ev, source="MANUAL", warnings=warns, confidence=1.0, candidates=[])


def parse_events(text: str) -> dict[str, int]:
    """'ADDRESS=10,TAKEAWAY_END=20,TOP=40,IMPACT=50,FINISH=70' -> dict."""
    out: dict[str, int] = {}
    for part in text.split(","):
        if not part.strip():
            continue
        k, _, val = part.partition("=")
        k = k.strip().upper()
        if k not in C.EVENTS:
            raise ValueError(f"unknown event {k}")
        out[k] = int(val)
    missing = [e for e in C.EVENTS if e not in out]
    if missing:
        raise ValueError(f"missing events: {missing}")
    return out
