"""Banded DTW in numpy (pipeline.md section 7).

* NaN-aware Euclidean frame distance: missing dimensions are dropped and the
  squared sum is rescaled by (D / valid dims).
* Sakoe-Chiba band in normalized time: |i/(N-1) - j/(M-1)| <= band. The band is
  widened automatically when it would make the end cell unreachable (very
  unequal lengths).
* Cumulative cost is filled one anti-diagonal at a time (vectorized), so a
  300x300 problem takes a few milliseconds.
"""

from __future__ import annotations

import numpy as np

from golfswing import constants as C


def distance_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(N, D) x (M, D) -> (N, M) NaN-aware Euclidean distance. All-NaN pairs -> NaN."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    D = a.shape[1]
    diff = a[:, None, :] - b[None, :, :]  # (N, M, D); a few MB for 300x300x12
    ok = np.isfinite(diff)
    sq = np.where(ok, diff * diff, 0.0).sum(axis=2)
    cnt = ok.sum(axis=2)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = np.sqrt(sq * (D / cnt))
    d[cnt == 0] = np.nan
    return d


def band_mask(n: int, m: int, band: float) -> np.ndarray:
    i = np.arange(n)[:, None] / max(1, n - 1)
    j = np.arange(m)[None, :] / max(1, m - 1)
    return np.abs(i - j) <= band + 1e-12


def _accumulate(cost: np.ndarray) -> np.ndarray:
    n, m = cost.shape
    acc = np.full((n, m), np.inf)
    acc[0, 0] = cost[0, 0]
    for k in range(1, n + m - 1):
        i = np.arange(max(0, k - m + 1), min(n, k + 1))
        j = k - i
        c = cost[i, j]
        best = np.full(len(i), np.inf)
        ok = (i > 0) & (j > 0)
        best[ok] = acc[i[ok] - 1, j[ok] - 1]
        ok = i > 0
        best[ok] = np.minimum(best[ok], acc[i[ok] - 1, j[ok]])
        ok = j > 0
        best[ok] = np.minimum(best[ok], acc[i[ok], j[ok] - 1])
        acc[i, j] = c + best
    return acc


def _backtrack(acc: np.ndarray) -> list[tuple[int, int]]:
    i, j = acc.shape[0] - 1, acc.shape[1] - 1
    path = [(i, j)]
    while i > 0 or j > 0:
        if i == 0:
            j -= 1
        elif j == 0:
            i -= 1
        else:
            opts = (acc[i - 1, j - 1], acc[i - 1, j], acc[i, j - 1])
            k = int(np.argmin(opts))
            if k == 0:
                i, j = i - 1, j - 1
            elif k == 1:
                i -= 1
            else:
                j -= 1
        path.append((i, j))
    path.reverse()
    return path


def dtw(a: np.ndarray, b: np.ndarray, band: float = C.DTW_BAND) -> tuple[list[tuple[int, int]], np.ndarray]:
    """Align sequences a (N, D) and b (M, D).

    Returns (path, pair_distances) where path is a monotone list of (i, j) from
    (0, 0) to (N-1, M-1) and pair_distances the frame distance of each pair
    (NaN where no dimension was comparable).
    """
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if a.ndim == 1:
        a = a[:, None]
    if b.ndim == 1:
        b = b[:, None]
    n, m = len(a), len(b)
    if n == 0 or m == 0:
        raise ValueError("empty sequence")
    dist = distance_matrix(a, b)
    finite = dist[np.isfinite(dist)]
    fill = float(finite.max()) if finite.size else 1.0
    cost = np.where(np.isfinite(dist), dist, fill)
    w = band
    while True:
        masked = np.where(band_mask(n, m, w), cost, np.inf)
        acc = _accumulate(masked)
        if np.isfinite(acc[-1, -1]) or w >= 1.0:
            break
        w = min(1.0, w * 2 + 1.0 / max(1, min(n, m) - 1))
    path = _backtrack(acc)
    pd = np.array([dist[i, j] for i, j in path])
    return path, pd
