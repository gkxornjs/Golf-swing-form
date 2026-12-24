"""Missing-data handling, interpolation, smoothing and body normalization (pipeline.md 4).

Arrays use NaN for missing coordinates:
  image: (F, 13, 2) image-normalized x, y (y down)
  vis:   (F, 13) visibility
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from golfswing import constants as C


# ----------------------------------------------------------------------- missing / interp

def mask_low_visibility(image: np.ndarray, vis: np.ndarray,
                        threshold: float = C.VISIBILITY_THRESHOLD) -> np.ndarray:
    """Return a copy of ``image`` with joints below the visibility threshold set to NaN."""
    out = np.array(image, dtype=float, copy=True)
    out[np.asarray(vis) < threshold] = np.nan
    return out


def interpolate_gaps(x: np.ndarray, max_gap: int = C.MAX_INTERP_GAP) -> np.ndarray:
    """Linearly fill interior NaN runs of length <= max_gap along axis 0.

    Works on arrays shaped (F, ...). A coordinate pair is treated per scalar
    column; callers pass x/y together so they share the same NaN pattern.
    Edge runs (no valid value on one side) are left NaN.
    """
    arr = np.array(x, dtype=float, order="C", copy=True)  # C order: reshape below must be a view
    flat = arr.reshape(arr.shape[0], -1)
    n = flat.shape[0]
    idx = np.arange(n)
    for c in range(flat.shape[1]):
        col = flat[:, c]
        nan = np.isnan(col)
        if not nan.any() or nan.all():
            continue
        # run-length of NaN segments
        d = np.diff(np.concatenate([[0], nan.astype(np.int8), [0]]))
        starts = np.flatnonzero(d == 1)
        ends = np.flatnonzero(d == -1)  # exclusive
        valid = ~nan
        for s, e in zip(starts, ends):
            if s == 0 or e == n or (e - s) > max_gap:
                continue
            col[s:e] = np.interp(idx[s:e], idx[valid], col[valid])
    return arr


@lru_cache(maxsize=16)
def savgol_coeffs(window: int = C.SAVGOL_WINDOW, order: int = C.SAVGOL_ORDER) -> np.ndarray:
    """Least-squares smoothing coefficients for the centre sample (no SciPy)."""
    half = window // 2
    t = np.arange(-half, half + 1, dtype=float)
    A = np.vander(t, order + 1, increasing=True)  # (window, order+1)
    # centre value = first row of pinv(A)
    return np.linalg.pinv(A)[0]


def _savgol_run(y: np.ndarray, window: int, order: int) -> np.ndarray:
    n = len(y)
    if n < window:
        if n >= order + 2:
            t = np.arange(n, dtype=float)
            return np.polyval(np.polyfit(t, y, order), t)
        return y.copy()
    half = window // 2
    out = np.empty_like(y)
    out[half:n - half] = np.convolve(y, savgol_coeffs(window, order)[::-1], mode="valid")
    t = np.arange(window, dtype=float)
    head = np.polyfit(t, y[:window], order)
    tail = np.polyfit(t, y[-window:], order)
    out[:half] = np.polyval(head, t[:half])
    out[n - half:] = np.polyval(tail, t[window - half:])
    return out


def savgol_smooth(x: np.ndarray, window: int = C.SAVGOL_WINDOW,
                  order: int = C.SAVGOL_ORDER) -> np.ndarray:
    """Savitzky-Golay smoothing along axis 0, applied per contiguous non-NaN run."""
    arr = np.array(x, dtype=float, order="C", copy=True)  # C order: reshape below must be a view
    flat = arr.reshape(arr.shape[0], -1)
    for c in range(flat.shape[1]):
        col = flat[:, c]
        valid = ~np.isnan(col)
        if not valid.any():
            continue
        d = np.diff(np.concatenate([[0], valid.astype(np.int8), [0]]))
        for s, e in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
            col[s:e] = _savgol_run(col[s:e], window, order)
    return arr


def segment_bounds(n: int, cuts: list[int] | None) -> list[tuple[int, int]]:
    """[(start, end_exclusive)] of shots separated by hard cuts (cut = first frame of a new shot)."""
    edges = [0] + sorted(c for c in (cuts or []) if 0 < c < n) + [n]
    return [(a, b) for a, b in zip(edges, edges[1:]) if b > a]


def clean_landmarks(image_raw: np.ndarray, vis: np.ndarray,
                    cuts: list[int] | None = None) -> tuple[np.ndarray, float]:
    """visibility mask -> gap interpolation -> smoothing, never across a hard cut.

    Returns (image, interpolated_ratio) where interpolated_ratio is the share of
    joint-frames that were missing (vis < 0.5) but received an interpolated value.
    """
    masked = mask_low_visibility(image_raw, vis)
    bounds = segment_bounds(len(masked), cuts)
    filled = np.concatenate([interpolate_gaps(masked[a:b]) for a, b in bounds])
    smooth = np.concatenate([savgol_smooth(filled[a:b]) for a, b in bounds])
    missing_before = np.isnan(masked[..., 0])
    present_after = ~np.isnan(filled[..., 0])
    interp_ratio = float((missing_before & present_after).sum() / max(1, missing_before.size))
    return smooth, interp_ratio


def core_missing_ratio(image: np.ndarray, joints: list[int] | None = None) -> dict[str, float]:
    """Missing ratio per core joint after interpolation."""
    return {C.JOINTS[j]: float(np.isnan(image[:, j, 0]).mean()) for j in (joints or C.CORE_JOINTS)}


# ----------------------------------------------------------------------- normalization

def to_pixels(image: np.ndarray, width: int, height: int) -> np.ndarray:
    return np.asarray(image, dtype=float) * np.array([width, height], dtype=float)


def pelvis_center_px(px: np.ndarray) -> np.ndarray:
    return (px[:, C.L_HIP] + px[:, C.R_HIP]) / 2.0


def torso_length_px(px: np.ndarray) -> np.ndarray:
    sh = (px[:, C.L_SHOULDER] + px[:, C.R_SHOULDER]) / 2.0
    return np.linalg.norm(sh - pelvis_center_px(px), axis=-1)


def torso_scale(px: np.ndarray, frames: slice | np.ndarray | None = None) -> float:
    """Median torso length over the given frames (all frames if None)."""
    tl = torso_length_px(px)
    if frames is not None:
        tl = tl[frames]
    tl = tl[np.isfinite(tl)]
    if tl.size == 0:
        tl = torso_length_px(px)
        tl = tl[np.isfinite(tl)]
    if tl.size == 0:
        return float("nan")
    return float(np.median(tl))


def address_scale_window(times: np.ndarray, address: int,
                         window_sec: float = C.ADDRESS_SCALE_WINDOW_SEC) -> np.ndarray:
    """Frame indices in [t(ADDRESS) - window, t(ADDRESS)]."""
    t0 = times[address]
    return np.flatnonzero((times >= t0 - window_sec - 1e-9) & (np.arange(len(times)) <= address))


def to_body(image: np.ndarray, width: int, height: int, scale: float) -> np.ndarray:
    """Body coordinates: pelvis-centred, scaled by torso length, y up (pose-sequence.md 2.2)."""
    px = to_pixels(image, width, height)
    origin = pelvis_center_px(px)[:, None, :]
    body = (px - origin) / scale
    body[..., 1] *= -1.0
    return body


def hand_mid(body: np.ndarray) -> np.ndarray:
    """Midpoint of both wrists; falls back to the visible wrist if one is missing."""
    w = body[:, [C.L_WRIST, C.R_WRIST]]
    both = np.isfinite(w[..., 0])
    cnt = both.sum(axis=1)[:, None]
    tot = np.where(both[..., None], w, 0.0).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(cnt > 0, tot / np.maximum(cnt, 1), np.nan)


def fill_for_signal(x: np.ndarray) -> np.ndarray:
    """Fill every NaN by linear interpolation (edges held). Only for event detection signals."""
    arr = np.array(x, dtype=float, order="C", copy=True)  # C order: reshape below must be a view
    flat = arr.reshape(arr.shape[0], -1)
    idx = np.arange(flat.shape[0])
    for c in range(flat.shape[1]):
        col = flat[:, c]
        ok = np.isfinite(col)
        if ok.any() and not ok.all():
            col[~ok] = np.interp(idx[~ok], idx[ok], col[ok])
    return arr
