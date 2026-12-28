"""result.json / detail.json / pose.json / error.json assembly, writer order, baseline comparison."""

import json
import os
import uuid

import numpy as np
import pytest

from conftest import build
from golfswing import pipeline as P
from golfswing import result_writer as W
from golfswing import schemas
from golfswing.baseline import load_baseline
from golfswing.catalog import load_catalog
from golfswing.errors import ERROR_DEFAULTS, AnalysisError
from golfswing.report import ReportRequest, build_report
from golfswing.synthetic import SwingSpec, make_swing


@pytest.fixture(scope="module")
def cat():
    return load_catalog()


def req(seq, **kw):
    base = dict(analysis_id=seq.analysis_id or str(uuid.uuid4()), video_id=str(uuid.uuid4()),
                camera_view="FACE_ON", club_type="IRON", handedness="RIGHT")
    base.update(kw)
    return ReportRequest(**base)


def with_refs(result, aid):
    r = dict(result)
    r["detailRef"] = {"key": f"results/{aid}/detail.json", "sizeBytes": 1}
    r["poseRef"] = {"key": f"results/{aid}/pose.json", "sizeBytes": 1}
    return r


def test_result_and_detail_match_contract_schemas(user_seq, cat):
    result, detail = build_report(user_seq, req(user_seq, handedness=None), cat)
    assert schemas.errors(with_refs(result, user_seq.analysis_id), "result") == []
    assert schemas.errors(detail, "detail") == []
    assert result["schemaVersion"] == detail["schemaVersion"] == "0.4.0"
    assert result["pipeline"]["rulesVersion"] == cat.version
    assert result["handedness"] == {"value": "RIGHT", "assumed": True}
    assert "HANDEDNESS_ASSUMED" in [w["code"] for w in result["warnings"]]
    assert "baselineComparison" not in result and "baseline" not in detail
    F = user_seq.frame_count
    assert len(detail["landmarks"]) == len(detail["visibility"]) == len(detail["timeSec"]) == F
    assert all(len(ts["values"]) == F for ts in detail["timeSeries"])
    assert detail["events"] == user_seq.events
    ids = [c["metricId"] for c in result["checks"]]
    assert len(ids) == len(set(ids))  # metricId unique
    assert {t["metricId"] for t in result["summary"]["topImprovements"]} <= set(ids)
    assert detail["checkOverlays"] and all(o["metricId"] in ids for o in detail["checkOverlays"])
    tc = next(c for c in result["checks"] if c["metricId"] == "TEMPO_RATIO")
    assert result["swing"]["tempo"]["ratio"] == tc["value"]


def test_down_the_line_report(cat):
    u, _ = build(make_swing(noise=0.001), view="DOWN_THE_LINE")
    result, detail = build_report(u, req(u, camera_view="DOWN_THE_LINE", club_type="DRIVER"), cat)
    assert schemas.errors(with_refs(result, u.analysis_id), "result") == []
    assert schemas.errors(detail, "detail") == []
    assert {c["metricId"] for c in result["checks"]} == {m["metricId"] for m in cat.metrics_for_view("DOWN_THE_LINE")}
    assert {t["seriesId"] for t in detail["timeSeries"]} == {
        "LEAD_ARM_ANGLE", "SPINE_FORWARD_BEND", "LEAD_KNEE_FLEX", "TRAIL_KNEE_FLEX", "PELVIS_THRUST", "HEAD_LIFT"}


# --------------------------------------------------------------------------- baseline

def test_baseline_comparison_identical_swing(cat):
    sw = make_swing(noise=0.0)
    u, _ = build(sw)
    b, _ = build(sw)
    result, detail = build_report(u, req(u), cat, baseline=b)
    assert schemas.errors(with_refs(result, u.analysis_id), "result") == []
    assert schemas.errors(detail, "detail") == []
    bc = result["baselineComparison"]
    assert bc["baselineAnalysisId"] == b.analysis_id
    assert bc["similarityScore"] == pytest.approx(100.0)
    assert {c["metricId"] for c in bc["checks"]} == {c["metricId"] for c in result["checks"]}
    assert all(c["diff"] in (0, 0.0, None) for c in bc["checks"])
    assert all(c["verdict"] == c["baselineVerdict"] for c in bc["checks"])
    path = detail["baseline"]["alignment"]["path"]
    assert all(a == c for a, c in path)
    assert len(detail["baseline"]["overlay"]["landmarks"]) == u.frame_count


def test_baseline_tempo_difference_and_mirroring(cat):
    u, _ = build(make_swing(swings=[SwingSpec(backswing_sec=0.7, downswing_sec=0.3)], noise=0.001))
    b, _ = build(make_swing(swings=[SwingSpec(backswing_sec=1.1, downswing_sec=0.24)], noise=0.001,
                            handedness="LEFT"), hand="LEFT")
    result, detail = build_report(u, req(u), cat, baseline=b)
    bc = result["baselineComparison"]
    assert bc["orientation"] == {"baselineHandedness": "LEFT", "mirrored": True}
    assert bc["baselineTempo"]["ratio"] > result["swing"]["tempo"]["ratio"]
    tempo = next(c for c in bc["checks"] if c["metricId"] == "TEMPO_RATIO")
    assert tempo["diff"] == pytest.approx(tempo["value"] - tempo["baselineValue"], abs=0.011)
    path = detail["baseline"]["alignment"]["path"]
    us, rs = [p[0] for p in path], [p[1] for p in path]
    assert us == sorted(us) and rs == sorted(rs)
    for e in bc["events"]:  # events are anchors of the piecewise DTW
        if e["event"] != "TAKEAWAY_END":
            assert [e["frame"], e["baselineFrame"]] in path


def test_baseline_club_and_model_warnings(user_seq, cat):
    b, _ = build(make_swing(noise=0.001, seed=4), club="DRIVER")
    b.extractor = dict(b.extractor, model="pose_landmarker_heavy")
    result, _ = build_report(user_seq, req(user_seq), cat, baseline=b)
    codes = {w["code"] for w in result["warnings"]}
    assert {"BASELINE_CLUB_TYPE_MISMATCH", "BASELINE_MODEL_MISMATCH"} <= codes
    assert "baselineComparison" in result


@pytest.mark.parametrize("raw,code", [
    (None, "BASELINE_NOT_FOUND"),
    (b"{not json", "BASELINE_INVALID"),
    (json.dumps({"schemaVersion": "9.0.0"}), "BASELINE_INVALID"),
    (json.dumps({"schemaVersion": "0.3.1"}), "BASELINE_INVALID"),
])
def test_load_baseline_problems(raw, code):
    bl = load_baseline(raw, expected_analysis_id=None, camera_view="FACE_ON")
    assert bl.sequence is None and bl.warning == code


def test_load_baseline_view_and_id_mismatch(user_seq):
    doc = user_seq.to_dict()
    assert load_baseline(doc, expected_analysis_id=user_seq.analysis_id, camera_view="FACE_ON").warning is None
    assert load_baseline(doc, expected_analysis_id=None,
                         camera_view="DOWN_THE_LINE").warning == "BASELINE_VIEW_MISMATCH"
    assert load_baseline(doc, expected_analysis_id=str(uuid.uuid4()),
                         camera_view="FACE_ON").warning == "BASELINE_INVALID"


@pytest.mark.parametrize("raw,code", [(None, "BASELINE_NOT_FOUND"), (b"[]", "BASELINE_INVALID")])
def test_analyze_baseline_problem_is_warning_not_failure(tmp_path, user_seq, raw, code):
    out = P.analyze(str(tmp_path), analysis_id=user_seq.analysis_id, video_id=str(uuid.uuid4()),
                    camera_view="FACE_ON", club_type="IRON", handedness="RIGHT", pose=user_seq,
                    baseline=raw, baseline_requested=True, baseline_analysis_id=str(uuid.uuid4()))
    assert out.status == "COMPLETED" and code in out.warnings
    res = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert "baselineComparison" not in res
    assert schemas.errors(res, "result") == []


# --------------------------------------------------------------------------- writer / errors

def test_writer_success_order_refs_and_pose(tmp_path, user_seq, cat):
    result, detail = build_report(user_seq, req(user_seq), cat)
    prefix = W.default_prefix(user_seq.analysis_id)
    files = W.write_success(str(tmp_path), prefix, result, detail, user_seq.to_dict())
    assert [os.path.basename(f) for f in files] == ["pose.json", "detail.json", "result.json"]
    mt = [os.stat(f).st_mtime_ns for f in files]
    assert mt == sorted(mt)
    res = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert res["detailRef"]["key"] == f"{prefix}detail.json"
    assert res["detailRef"]["sizeBytes"] == (tmp_path / "detail.json").stat().st_size
    assert res["poseRef"] == {"key": f"{prefix}pose.json", "sizeBytes": (tmp_path / "pose.json").stat().st_size}
    assert schemas.errors(res, "result") == []
    pose = json.loads((tmp_path / "pose.json").read_text(encoding="utf-8"))
    assert schemas.errors(pose, "pose") == [] and pose["schemaVersion"] == "0.3.1"
    assert not (tmp_path / "error.json").exists()


def test_writer_refuses_invalid_result(tmp_path, user_seq, cat):
    result, detail = build_report(user_seq, req(user_seq), cat)
    result["status"] = "FAILED"
    with pytest.raises(ValueError):
        W.write_success(str(tmp_path), "results/x/", result, detail, user_seq.to_dict())
    assert os.listdir(tmp_path) == []


def test_error_codes_match_contract():
    enum = schemas.error_schema()["$defs"]["errorCode"]["enum"]
    assert sorted(ERROR_DEFAULTS) == sorted(enum) and len(enum) == 11


@pytest.mark.parametrize("code", sorted(ERROR_DEFAULTS))
def test_error_doc_matches_schema_for_every_code(tmp_path, code):
    aid = str(uuid.uuid4())
    err = AnalysisError(code, detail={"durationSec": 17.2, "nested": {"x": 1}})
    doc = W.error_doc(aid, err, video_id=str(uuid.uuid4()), baseline_analysis_id=str(uuid.uuid4()),
                      processing_ms=12, attempt=2)
    assert "nested" not in doc["detail"]  # non-scalar detail values are dropped
    assert doc["schemaVersion"] == "0.3.0"
    p = W.write_error(str(tmp_path), doc)
    assert os.path.basename(p) == "error.json"
    assert schemas.errors(json.loads(open(p, encoding="utf-8").read()), "error") == []
    assert doc["retryable"] == (code in ("PROCESSING_TIMEOUT", "INTERNAL_ERROR"))


def test_result_is_reproducible_from_pose_json(tmp_path, user_seq, cat):
    """The stored pose.json reproduces the result (used when it becomes a baseline)."""
    out = P.analyze(str(tmp_path), analysis_id=user_seq.analysis_id, video_id=str(uuid.uuid4()),
                    camera_view="FACE_ON", club_type="IRON", handedness="RIGHT", pose=user_seq)
    assert out.status == "COMPLETED"
    res = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    again, _ = build_report(P.load_user_pose(str(tmp_path / "pose.json")), req(user_seq), cat)
    assert [c["value"] for c in again["checks"]] == [c["value"] for c in res["checks"]]
    assert again["summary"] == res["summary"]
    assert np.isfinite(user_seq.scale)
