"""Per-frame swing metrics (pipeline.md section 6).

All angles are 2D projected angles computed in pixel space (aspect-correct),
in degrees. Displacements are in torso lengths (S). NaN = not measurable.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from golfswing import constants as C

# metricId -> (unit, reliability per camera view; missing view = not measurable)
METRICS: dict[str, tuple[str, dict[str, str]]] = {
    "LEAD_ARM_ANGLE": ("DEGREE", {"FACE_ON": "MEDIUM", "DOWN_THE_LINE": "LOW"}),
    "SPINE_SIDE_BEND": ("DEGREE", {"FACE_ON": "MEDIUM"}),
    "SPINE_FORWARD_BEND": ("DEGREE", {"DOWN_THE_LINE": "MEDIUM"}),
    "SHOULDER_TILT": ("DEGREE", {"FACE_ON": "MEDIUM"}),
    "SHOULDER_TURN_EST": ("DEGREE", {"FACE_ON": "LOW"}),
    "HIP_TURN_EST": ("DEGREE", {"FACE_ON": "LOW"}),
    "LEAD_KNEE_FLEX": ("DEGREE", {"FACE_ON": "LOW", "DOWN_THE_LINE": "LOW"}),
    "TRAIL_KNEE_FLEX": ("DEGREE", {"FACE_ON": "LOW", "DOWN_THE_LINE": "MEDIUM"}),
    "PELVIS_SWAY": ("TORSO_LENGTH", {"FACE_ON": "MEDIUM"}),
    "PELVIS_THRUST": ("TORSO_LENGTH", {"DOWN_THE_LINE": "MEDIUM"}),
    "HEAD_SWAY": ("TORSO_LENGTH", {"FACE_ON": "MEDIUM"}),
}

HAND_PATH_RELIABILITY = {"FACE_ON": "MEDIUM", "DOWN_THE_LINE": "MEDIUM"}

METRIC_LABEL_KO = {
    "LEAD_ARM_ANGLE": "리드 팔 각도",
    "SPINE_SIDE_BEND": "척추 측면 기울기",
    "SPINE_FORWARD_BEND": "척추 전방 숙임",
    "SHOULDER_TILT": "어깨 기울기",
    "SHOULDER_TURN_EST": "어깨 회전(추정)",
    "HIP_TURN_EST": "골반 회전(추정)",
    "LEAD_KNEE_FLEX": "리드 무릎 굽힘",
    "TRAIL_KNEE_FLEX": "트레일 무릎 굽힘",
    "PELVIS_SWAY": "골반 좌우 이동",
    "PELVIS_THRUST": "골반 전방 이동",
    "HEAD_SWAY": "머리 좌우 이동",
}


def metrics_for_view(camera_view: str) -> list[str]:
    return [m for m, (_, rel) in METRICS.items() if camera_view in rel]


@dataclass(frozen=True)
class Sides:
    shoulder: tuple[int, int]  # (lead, trail)
    elbow: tuple[int, int]
    wrist: tuple[int, int]
    hip: tuple[int, int]
    knee: tuple[int, int]
    ankle: tuple[int, int]


def sides(handedness: str) -> Sides:
    if handedness == "RIGHT":  # lead = left side of the body
        return Sides((C.L_SHOULDER, C.R_SHOULDER), (C.L_ELBOW, C.R_ELBOW), (C.L_WRIST, C.R_WRIST),
                     (C.L_HIP, C.R_HIP), (C.L_KNEE, C.R_KNEE), (C.L_ANKLE, C.R_ANKLE))
    return Sides((C.R_SHOULDER, C.L_SHOULDER), (C.R_ELBOW, C.L_ELBOW), (C.R_WRIST, C.L_WRIST),
                 (C.R_HIP, C.L_HIP), (C.R_KNEE, C.L_KNEE), (C.R_ANKLE, C.L_ANKLE))


def interior_angle(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Angle ABC in degrees for arrays (F, 2)."""
    u, v = a - b, c - b
    nu, nv = np.linalg.norm(u, axis=-1), np.linalg.norm(v, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cos = np.sum(u * v, axis=-1) / (nu * nv)
    return np.degrees(np.arccos(np.clip(cos, -1.0, 1.0)))


def _avg_at(x: np.ndarray, i: int) -> np.ndarray:
    lo, hi = max(0, i - 1), min(len(x), i + 2)
    with np.errstate(invalid="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanmean(x[lo:hi], axis=0)


def target_sign(px_up: np.ndarray, handedness: str, camera_view: str, address: int) -> float:
    """+1 if the target (FACE_ON) / ball side (DOWN_THE_LINE) is toward image +x."""
    s = sides(handedness)
    if camera_view == "FACE_ON":
        d = px_up[:, s.shoulder[0], 0] - px_up[:, s.shoulder[1], 0]
    else:
        hands = (px_up[:, C.L_WRIST] + px_up[:, C.R_WRIST]) / 2
        pelvis = (px_up[:, C.L_HIP] + px_up[:, C.R_HIP]) / 2
        d = hands[:, 0] - pelvis[:, 0]
    val = _avg_at(d, address)
    if not np.isfinite(val):
        finite = d[np.isfinite(d)]
        val = float(np.median(finite)) if finite.size else 1.0
    return 1.0 if val >= 0 else -1.0


def compute_metrics(image: np.ndarray, width: int, height: int, scale: float,
                    handedness: str, camera_view: str, address: int,
                    direction: float | None = None) -> dict[str, np.ndarray]:
    """Return metricId -> (F,) values for the metrics measurable in ``camera_view``."""
    px = np.asarray(image, dtype=float) * np.array([width, height], dtype=float)
    P = px.copy()
    P[..., 1] *= -1.0  # y up
    s = sides(handedness)
    d = direction if direction is not None else target_sign(P, handedness, camera_view, address)
    pelvis = (P[:, C.L_HIP] + P[:, C.R_HIP]) / 2
    shc = (P[:, C.L_SHOULDER] + P[:, C.R_SHOULDER]) / 2
    spine = shc - pelvis
    out: dict[str, np.ndarray] = {}
    for m in metrics_for_view(camera_view):
        if m == "LEAD_ARM_ANGLE":
            v = interior_angle(P[:, s.shoulder[0]], P[:, s.elbow[0]], P[:, s.wrist[0]])
        elif m == "SPINE_SIDE_BEND":
            # tilt of pelvis->shoulder line from vertical, toward trail side positive
            v = np.degrees(np.arctan2(-d * spine[:, 0], spine[:, 1]))
        elif m == "SPINE_FORWARD_BEND":
            v = np.degrees(np.arctan2(d * spine[:, 0], spine[:, 1]))
        elif m == "SHOULDER_TILT":
            vec = P[:, s.shoulder[0]] - P[:, s.shoulder[1]]
            v = np.degrees(np.arctan2(-vec[:, 1], np.abs(vec[:, 0])))
        elif m in ("SHOULDER_TURN_EST", "HIP_TURN_EST"):
            a, b = (s.shoulder if m == "SHOULDER_TURN_EST" else s.hip)
            w = np.abs(P[:, a, 0] - P[:, b, 0])
            w0 = _avg_at(w, address)
            with np.errstate(invalid="ignore", divide="ignore"):
                v = np.degrees(np.arccos(np.clip(w / w0, 0.0, 1.0)))
        elif m == "LEAD_KNEE_FLEX":
            v = 180.0 - interior_angle(P[:, s.hip[0]], P[:, s.knee[0]], P[:, s.ankle[0]])
        elif m == "TRAIL_KNEE_FLEX":
            v = 180.0 - interior_angle(P[:, s.hip[1]], P[:, s.knee[1]], P[:, s.ankle[1]])
        elif m in ("PELVIS_SWAY", "PELVIS_THRUST"):
            v = (pelvis[:, 0] - _avg_at(pelvis[:, 0], address)) * d / scale
        elif m == "HEAD_SWAY":
            nose = P[:, C.NOSE, 0]
            v = (nose - _avg_at(nose, address)) * d / scale
        else:  # pragma: no cover
            continue
        out[m] = np.asarray(v, dtype=float)
    return out


def canonical_body(body: np.ndarray, handedness: str, direction: float) -> np.ndarray:
    """Body coords with target toward +x and joint labels mapped so that the
    LEFT_* slots always hold the lead side (i.e. a right-handed layout)."""
    out = np.array(body, dtype=float, copy=True)
    out[..., 0] *= direction
    if handedness == "LEFT":
        out = out[:, C.LR_SWAP]
    return out


def from_canonical(canon: np.ndarray, handedness: str, direction: float) -> np.ndarray:
    out = np.array(canon, dtype=float, copy=True)
    if handedness == "LEFT":
        out = out[:, C.LR_SWAP]
    out[..., 0] *= direction
    return out


DTW_JOINTS = [C.L_SHOULDER, C.R_SHOULDER, C.L_ELBOW, C.R_ELBOW, C.L_WRIST, C.R_WRIST]


def dtw_features(canon: np.ndarray) -> np.ndarray:
    """(F, 12) feature vectors: upper-body joints in canonical body coords."""
    return canon[:, DTW_JOINTS].reshape(len(canon), -1)
