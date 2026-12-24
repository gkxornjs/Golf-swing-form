import numpy as np
import pytest

from golfswing import normalize as N
from golfswing import segment as S
from golfswing.errors import AnalysisError
from golfswing.synthetic import SwingSpec, make_swing


def body_of(sw):
    img, _ = N.clean_landmarks(sw.image, sw.visibility)
    s0 = N.torso_scale(N.to_pixels(img, sw.width, sw.height))
    return N.to_body(img, sw.width, sw.height, s0)


def assert_close(got, truth, tol=2):
    for k in ("ADDRESS", "TOP", "IMPACT"):
        assert abs(got[k] - truth[k]) <= tol, (k, got, truth)
    assert abs(got["TAKEAWAY_END"] - truth["TAKEAWAY_END"]) <= 3
    assert abs(got["FINISH"] - truth["FINISH"]) <= 3


def test_single_swing_events_within_two_frames():
    sw = make_swing(noise=0.002, seed=1)
    seg = S.detect_swing(body_of(sw), sw.times, sw.visibility)
    assert_close(seg.events, sw.events)
    assert seg.source == "AUTO"
    assert seg.confidence > 0.8
    assert seg.warnings == []


def test_waggle_before_swing_is_ignored():
    sw = make_swing(waggle_sec=2.0, noise=0.002, seed=2)
    seg = S.detect_swing(body_of(sw), sw.times, sw.visibility)
    assert_close(seg.events, sw.events)


def test_continuous_drill_picks_fullest_swing():
    swings = [SwingSpec(top_deg=-80, finish_deg=80), SwingSpec(top_deg=-110),
              SwingSpec(top_deg=-155), SwingSpec(top_deg=-90)]
    sw = make_swing(swings=swings, continuous=True, noise=0.002, seed=3)
    seg = S.detect_swing(body_of(sw), sw.times, sw.visibility)
    assert_close(seg.events, sw.events)  # truth = swing with largest |top|
    valid = [c for c in seg.candidates if c.valid]
    assert len(valid) >= 3
    # follow-through peaks must be rejected as tops
    assert any("follow-through" in c.reason for c in seg.candidates)
    assert "ADDRESS_NOT_STABLE" in seg.warnings  # no still address in a drill


def test_down_the_line_rule_also_rejects_follow_through_peaks():
    swings = [SwingSpec(top_deg=-100), SwingSpec(top_deg=-150)]
    sw = make_swing(swings=swings, continuous=True, noise=0.001, seed=4)
    seg = S.detect_swing(body_of(sw), sw.times, sw.visibility, camera_view="DOWN_THE_LINE")
    assert_close(seg.events, sw.events)


def test_left_handed_golfer():
    sw = make_swing(noise=0.002, seed=5, handedness="LEFT")
    seg = S.detect_swing(body_of(sw), sw.times, sw.visibility, handedness="LEFT")
    assert_close(seg.events, sw.events)


def test_no_swing_raises():
    sw = make_swing(swings=[SwingSpec(top_deg=-10, finish_deg=10)], noise=0.001)
    with pytest.raises(AnalysisError) as e:
        S.detect_swing(body_of(sw), sw.times)
    assert e.value.code == "SWING_NOT_DETECTED"


def test_too_slow_backswing_rejected():
    sw = make_swing(swings=[SwingSpec(backswing_sec=2.6)], noise=0.001)
    with pytest.raises(AnalysisError) as e:
        S.detect_swing(body_of(sw), sw.times)
    assert e.value.code == "SWING_NOT_DETECTED"


def test_manual_events_and_validation():
    sw = make_swing(noise=0.001)
    seg = S.manual_segmentation(body_of(sw), sw.times, sw.events)
    assert seg.source == "MANUAL" and seg.events == sw.events
    bad = dict(sw.events, TOP=sw.events["IMPACT"] + 1)
    with pytest.raises(AnalysisError):
        S.manual_segmentation(body_of(sw), sw.times, bad)


def test_parse_events():
    ev = S.parse_events("ADDRESS=1,TAKEAWAY_END=2,TOP=3,IMPACT=4,FINISH=5")
    assert ev == {"ADDRESS": 1, "TAKEAWAY_END": 2, "TOP": 3, "IMPACT": 4, "FINISH": 5}
    with pytest.raises(ValueError):
        S.parse_events("ADDRESS=1,TOP=3")


def test_finish_not_captured_warning():
    sw = make_swing(post_sec=0.0, noise=0.001)
    # cut the video in the middle of the follow-through
    cut = sw.events["IMPACT"] + 6
    img, vis, t = sw.image[:cut], sw.visibility[:cut], sw.times[:cut]
    sw.image, sw.visibility, sw.times = img, vis, t
    seg = S.detect_swing(body_of(sw), t, vis)
    assert seg.events["FINISH"] == cut - 1
    assert "FINISH_NOT_CAPTURED" in seg.warnings


def test_report_is_json_friendly():
    import json

    sw = make_swing(noise=0.001)
    seg = S.detect_swing(body_of(sw), sw.times)
    json.dumps(seg.report(sw.times))
    assert np.isfinite(seg.confidence)
