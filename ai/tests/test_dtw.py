import time

import numpy as np

from golfswing.dtw import band_mask, distance_matrix, dtw


def _monotone(path):
    for (i0, j0), (i1, j1) in zip(path, path[1:]):
        assert (i1 - i0, j1 - j0) in {(1, 0), (0, 1), (1, 1)}


def test_identical_sequences_give_diagonal_path():
    t = np.linspace(0, 1, 50)
    a = np.stack([np.sin(3 * t), np.cos(2 * t)], axis=1)
    path, d = dtw(a, a)
    assert path == [(i, i) for i in range(50)]
    assert np.allclose(d, 0)


def test_stretched_sequence_aligns_to_source_time():
    t_a = np.linspace(0, 1, 40)
    t_b = np.linspace(0, 1, 80) ** 1.3  # different length and non-uniform speed
    f = lambda t: np.stack([np.sin(4 * t), t ** 2], axis=1)  # noqa: E731
    path, d = dtw(f(t_a), f(t_b), band=0.3)
    _monotone(path)
    assert path[0] == (0, 0) and path[-1] == (39, 79)
    err = [abs(t_a[i] - t_b[j]) for i, j in path]
    assert np.mean(err) < 0.03
    assert np.nanmean(d) < 0.05


def test_nan_dimensions_are_ignored_and_rescaled():
    a = np.array([[1.0, 2.0, 3.0, 4.0]])
    b = np.array([[1.0, np.nan, 3.0, 6.0]])
    # valid dims: 0, 2, 3 -> sq = 4, scaled by 4/3
    assert distance_matrix(a, b)[0, 0] == np.sqrt(4 * 4 / 3)
    c = np.full((1, 4), np.nan)
    assert np.isnan(distance_matrix(a, c)[0, 0])
    path, d = dtw(np.vstack([a, c, a]), np.vstack([a, a]))
    _monotone(path)


def test_band_is_widened_for_very_unequal_lengths():
    a = np.random.default_rng(0).normal(size=(2, 3))
    b = np.random.default_rng(1).normal(size=(60, 3))
    assert not band_mask(2, 60, 0.2)[1, 1]
    path, _ = dtw(a, b, band=0.2)
    _monotone(path)
    assert path[-1] == (1, 59)


def test_single_frame_segments():
    path, d = dtw(np.zeros((1, 2)), np.ones((5, 2)))
    assert path == [(0, j) for j in range(5)]


def test_speed_300_by_300():
    rng = np.random.default_rng(0)
    a, b = rng.normal(size=(300, 12)), rng.normal(size=(300, 12))
    t = time.perf_counter()
    dtw(a, b)
    assert time.perf_counter() - t < 1.0
