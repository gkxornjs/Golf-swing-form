import numpy as np
import pytest

from golfswing import constants as C
from golfswing import normalize as N


def test_interpolate_short_gap_filled_long_gap_kept():
    x = np.arange(30, dtype=float)[:, None].repeat(2, axis=1)
    x[5:10] = np.nan     # 5 frames -> filled
    x[15:21] = np.nan    # 6 frames -> kept
    out = N.interpolate_gaps(x, max_gap=5)
    assert np.allclose(out[5:10, 0], np.arange(5, 10))
    assert np.isnan(out[15:21]).all()


def test_interpolate_edges_not_extrapolated():
    x = np.arange(10, dtype=float)[:, None]
    x[:2] = np.nan
    x[-1] = np.nan
    out = N.interpolate_gaps(x)
    assert np.isnan(out[:2]).all() and np.isnan(out[-1]).all()


def test_savgol_preserves_quadratic_and_reduces_noise():
    t = np.linspace(-1, 1, 60)
    y = 3 * t ** 2 - t + 0.5
    assert np.allclose(N.savgol_smooth(y[:, None])[:, 0], y, atol=1e-9)
    rng = np.random.default_rng(0)
    noisy = np.sin(4 * t) + rng.normal(0, 0.05, t.size)
    sm = N.savgol_smooth(noisy[:, None])[:, 0]
    assert np.std(sm - np.sin(4 * t)) < np.std(noisy - np.sin(4 * t))


def test_savgol_runs_split_by_nan():
    y = np.linspace(0, 1, 30)
    y[10:17] = np.nan
    out = N.savgol_smooth(y[:, None])[:, 0]
    assert np.isnan(out[10:17]).all()
    assert np.allclose(out[:10], y[:10]) and np.allclose(out[17:], y[17:])


def test_savgol_coeffs_match_reference_values():
    # classic 7-point quadratic smoothing: (-2, 3, 6, 7, 6, 3, -2) / 21
    assert np.allclose(N.savgol_coeffs(7, 2), np.array([-2, 3, 6, 7, 6, 3, -2]) / 21)


def test_clean_landmarks_masks_low_visibility():
    F = 40
    img = np.full((F, 13, 2), 0.5)
    vis = np.full((F, 13), 0.9)
    vis[10:13, 5] = 0.1  # short dropout -> interpolated
    vis[20:30, 6] = 0.1  # long dropout -> null
    out, ratio = N.clean_landmarks(img, vis)
    assert np.isfinite(out[10:13, 5]).all()
    assert np.isnan(out[20:30, 6]).all()
    assert ratio == pytest.approx(3 / (F * 13))


def test_body_coordinates_pelvis_origin_y_up():
    W, H = 1000, 2000
    img = np.full((1, 13, 2), np.nan)
    img[0, C.L_HIP] = [0.55, 0.5]
    img[0, C.R_HIP] = [0.45, 0.5]
    img[0, C.L_SHOULDER] = [0.55, 0.4]
    img[0, C.R_SHOULDER] = [0.45, 0.4]
    img[0, C.NOSE] = [0.5, 0.35]
    px = N.to_pixels(img, W, H)
    S = N.torso_scale(px)
    assert S == pytest.approx(200.0)  # 0.1 * 2000
    body = N.to_body(img, W, H, S)
    assert np.allclose((body[0, C.L_HIP] + body[0, C.R_HIP]) / 2, 0.0)
    assert body[0, C.NOSE, 1] == pytest.approx(1.5)  # above pelvis -> positive
    assert body[0, C.L_SHOULDER, 0] == pytest.approx(0.25)  # 50px / 200


def test_hand_mid_falls_back_to_single_wrist():
    body = np.full((2, 13, 2), np.nan)
    body[:, C.L_WRIST] = [[1, 1], [1, 1]]
    body[0, C.R_WRIST] = [3, 1]
    h = N.hand_mid(body)
    assert np.allclose(h[0], [2, 1]) and np.allclose(h[1], [1, 1])


def test_smoothing_handles_non_contiguous_input():
    # regression: fancy-indexed / transposed arrays must still be smoothed in place
    rng = np.random.default_rng(1)
    base = rng.normal(size=(50, 13, 2))
    nc = np.asfortranarray(base)
    assert not nc.flags.c_contiguous
    assert np.allclose(N.savgol_smooth(nc), N.savgol_smooth(base))
    assert not np.allclose(N.savgol_smooth(nc), base)
    gap = np.asfortranarray(base.copy())
    gap[10:12] = np.nan
    assert np.isfinite(N.interpolate_gaps(gap)[10:12]).all()
