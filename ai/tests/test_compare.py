import json
import os
import uuid

import numpy as np
import pytest

from conftest import build
from golfswing import constants as C
from golfswing import result_writer as W
from golfswing import schemas
from golfswing.compare import CompareRequest, compare
from golfswing.errors import ERROR_DEFAULTS, AnalysisError
from golfswing.synthetic import SwingSpec, make_swing


def req(seq, **kw):
    base = dict(analysis_id=seq.analysis_id or str(uuid.uuid4()), video_id=str(uuid.uuid4()),
                camera_view="FACE_ON", club_type="IRON", user_handedness="RIGHT")
    base.update(kw)
    return CompareRequest(**base)


def test_result_and_detail_match_contract_schemas(user_seq, ref_seq):
    result, detail = compare(user_seq, ref_seq, req(user_seq, user_handedness=None))
    result["detailRef"] = {"key": f"results/{user_seq.analysis_id}/detail.json", "sizeBytes": 1}
    assert schemas.errors(result, "result") == []
    assert schemas.errors(detail, "detail") == []
    assert len(detail["user"]["landmarks"]) == user_seq.frame_count
    assert len(detail["referenceOverlay"]["landmarks"]) == user_seq.frame_count
    for ts in detail["timeSeries"]:
        assert len(ts["user"]) == len(ts["reference"]) == user_seq.frame_count
    codes = [w["code"] for w in result["warnings"]]
    assert "HANDEDNESS_ASSUMED" in codes
    assert result["summary"]["orientation"]["handednessAssumed"] is True


def test_identical_swing_scores_100_and_zero_diffs():
    sw = make_swing(noise=0.0)
    u, _ = build(sw)
    r, _ = build(sw, kind="REFERENCE")
    result, detail = compare(u, r, req(u))
    s = result["summary"]
    assert s["overallScore"] == pytest.approx(100.0)
    assert s["highlights"] == []
    for m in s["metrics"]:
        for k in m["keyframes"]:
            assert k["diff"] in (0.0, None) or abs(k["diff"]) < 1e-6
    path = detail["alignment"]["path"]
    assert all(a == b for a, b in path)


def test_tempo_difference_is_aligned_by_dtw():
    u, _ = build(make_swing(swings=[SwingSpec(backswing_sec=0.7, downswing_sec=0.3)], noise=0.001))
    r, _ = build(make_swing(swings=[SwingSpec(backswing_sec=1.1, downswing_sec=0.24)], noise=0.001),
                 kind="REFERENCE")
    result, detail = compare(u, r, req(u))
    s = result["summary"]
    assert s["tempo"]["reference"]["ratio"] > s["tempo"]["user"]["ratio"]
    assert s["overallScore"] > 80  # same shapes, different timing
    path = detail["alignment"]["path"]
    us = [p[0] for p in path]
    rs = [p[1] for p in path]
    assert us == sorted(us) and rs == sorted(rs)
    ev_u = {e["event"]: e["userFrame"] for e in s["events"]}
    ev_r = {e["event"]: e["referenceFrame"] for e in s["events"]}
    for ev in C.EVENTS:  # events are anchors of the piecewise DTW
        assert [ev_u[ev], ev_r[ev]] in path


def test_different_posture_produces_highlight():
    u, _ = build(make_swing(swings=[SwingSpec(top_deg=-95)], noise=0.001))
    r, _ = build(make_swing(swings=[SwingSpec(top_deg=-160)], noise=0.001), kind="REFERENCE")
    result, _ = compare(u, r, req(u))
    hl = result["summary"]["highlights"]
    assert hl and len(hl) <= 3
    assert all(h["severity"] in ("MINOR", "MAJOR") for h in hl)
    assert result["summary"]["overallScore"] < 90
    rel = {m["metricId"]: m["reliability"] for m in result["summary"]["metrics"]}
    assert all(rel[h["metricId"]] != "LOW" for h in hl)


def test_left_handed_user_vs_right_handed_reference_is_mirrored():
    u, _ = build(make_swing(noise=0.0, handedness="LEFT"), hand="LEFT")
    r, _ = build(make_swing(noise=0.0), kind="REFERENCE")
    result, detail = compare(u, r, req(u, user_handedness="LEFT"))
    o = result["summary"]["orientation"]
    assert o["mirrored"] is True and o["userHandedness"] == "LEFT"
    assert result["summary"]["overallScore"] > 99
    # overlay of the (identical) pro swing lands on the user's own joints
    a, f = u.events["ADDRESS"], u.events["FINISH"]
    ov = np.array([[p if p is not None else [np.nan, np.nan] for p in fr]
                   for fr in detail["referenceOverlay"]["landmarks"][a:f + 1]], dtype=float)
    assert np.nanmax(np.abs(ov - u.image[a:f + 1])) < 0.01


def test_overlay_null_outside_swing(user_seq, ref_seq):
    _, detail = compare(user_seq, ref_seq, req(user_seq))
    ov = detail["referenceOverlay"]["landmarks"]
    assert ov[0] is None and ov[user_seq.events["ADDRESS"]] is not None


def test_camera_view_mismatch(user_seq, ref_seq):
    with pytest.raises(AnalysisError) as e:
        compare(user_seq, ref_seq, req(user_seq, camera_view="DOWN_THE_LINE"))
    assert e.value.code == "CAMERA_VIEW_MISMATCH"


def test_club_and_model_mismatch_warnings(user_seq, ref_seq):
    ref_seq.extractor = dict(ref_seq.extractor, model="pose_landmarker_heavy")
    result, _ = compare(user_seq, ref_seq, req(user_seq, club_type="DRIVER"))
    codes = {w["code"] for w in result["warnings"]}
    assert {"CLUB_TYPE_MISMATCH", "MODEL_MISMATCH"} <= codes


def test_user_pose_as_reference_requires_flag(user_seq):
    with pytest.raises(AnalysisError) as e:
        compare(user_seq, user_seq, req(user_seq))
    assert e.value.code == "REFERENCE_INVALID"
    result, _ = compare(user_seq, user_seq, req(user_seq), allow_user_reference=True)
    assert result["summary"]["overallScore"] == pytest.approx(100.0)


def test_down_the_line_metrics(tmp_path):
    u, _ = build(make_swing(noise=0.001), view="DOWN_THE_LINE")
    r, _ = build(make_swing(noise=0.001, seed=3), kind="REFERENCE", view="DOWN_THE_LINE")
    result, detail = compare(u, r, req(u, camera_view="DOWN_THE_LINE"))
    ids = {m["metricId"] for m in result["summary"]["metrics"]}
    assert ids == {"LEAD_ARM_ANGLE", "SPINE_FORWARD_BEND", "LEAD_KNEE_FLEX", "TRAIL_KNEE_FLEX",
                   "PELVIS_THRUST"}
    result["detailRef"] = {"key": "results/x/detail.json", "sizeBytes": 1}
    assert schemas.errors(detail, "detail") == []


# ------------------------------------------------------------------ writer

def test_writer_success_order_and_detail_ref(tmp_path, user_seq, ref_seq):
    result, detail = compare(user_seq, ref_seq, req(user_seq))
    prefix = W.default_prefix(user_seq.analysis_id)
    files = W.write_success(str(tmp_path), prefix, result, detail, user_seq.to_dict())
    assert [os.path.basename(f) for f in files] == ["pose.json", "detail.json", "result.json"]
    mt = [os.stat(f).st_mtime_ns for f in files]
    assert mt == sorted(mt)
    res = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert res["detailRef"]["key"] == f"results/{user_seq.analysis_id}/detail.json"
    assert res["detailRef"]["sizeBytes"] == (tmp_path / "detail.json").stat().st_size
    assert schemas.errors(res, "result") == []
    assert not (tmp_path / "error.json").exists()


@pytest.mark.parametrize("code", sorted(ERROR_DEFAULTS))
def test_error_doc_matches_schema_for_every_code(tmp_path, code):
    aid = str(uuid.uuid4())
    err = AnalysisError(code, detail={"durationSec": 17.2, "nested": {"x": 1}})
    doc = W.error_doc(aid, err, video_id=str(uuid.uuid4()), processing_ms=12)
    assert "nested" not in doc["detail"]  # non-scalar detail values are dropped
    p = W.write_error(str(tmp_path), doc)
    assert os.path.basename(p) == "error.json"
    assert schemas.errors(json.loads(open(p, encoding="utf-8").read()), "error") == []
    assert doc["retryable"] == (code in ("PROCESSING_TIMEOUT", "INTERNAL_ERROR"))


def test_writer_refuses_invalid_result(tmp_path, user_seq, ref_seq):
    result, detail = compare(user_seq, ref_seq, req(user_seq))
    result["status"] = "FAILED"
    with pytest.raises(ValueError):
        W.write_success(str(tmp_path), "results/x/", result, detail)
    assert not (tmp_path / "result.json").exists()
