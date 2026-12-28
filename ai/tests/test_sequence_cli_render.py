import json
import os
import uuid

import numpy as np
import pytest

from conftest import build
from golfswing import schemas
from golfswing.cli import main
from golfswing.errors import AnalysisError
from golfswing.sequence import PoseSequence
from golfswing.synthetic import make_swing, render_video


def test_pose_json_roundtrip_and_schema(tmp_path, user_seq):
    p = tmp_path / "pose.json"
    size = user_seq.save(str(p))
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert schemas.errors(doc, "pose") == []
    assert size == p.stat().st_size
    assert size / user_seq.frame_count < 700  # ~0.4-0.5 KB/frame per contract section 7
    back = PoseSequence.load(str(p))
    assert back.events == user_seq.events
    assert np.allclose(np.nan_to_num(back.image), np.nan_to_num(user_seq.image), atol=1e-4)
    assert np.allclose(np.nan_to_num(back.body), np.nan_to_num(user_seq.body), atol=1e-3)
    ev = doc["phases"]["events"]
    assert ev["ADDRESS"] < ev["TAKEAWAY_END"] < ev["TOP"] < ev["IMPACT"] <= ev["FINISH"]


def test_pose_nulls_for_long_gaps(tmp_path):
    from golfswing import constants as C

    seq, _ = build(make_swing(noise=0.001, gaps=[(C.NOSE, 5, 12)]))
    doc = seq.to_dict()
    assert doc["frames"]["image"][8][C.NOSE] is None
    assert doc["frames"]["body"][8][C.NOSE] is None
    assert schemas.errors(doc, "pose") == []


def test_pose_schema_version_and_user_requires_analysis_id(user_seq):
    doc = user_seq.to_dict()
    assert doc["schemaVersion"] == "0.3.1" and doc["kind"] == "USER"
    del doc["analysisId"]
    assert schemas.errors(doc, "pose")


def test_from_dict_rejects_major_version(user_seq):
    doc = user_seq.to_dict()
    doc["schemaVersion"] = "1.0.0"
    with pytest.raises(ValueError):
        PoseSequence.from_dict(doc)


def test_cli_synth_analyze_render(tmp_path, capsys):
    d = tmp_path
    assert main(["synth", "-o", str(d), "--videos"]) == 0
    capsys.readouterr()
    out = d / "out"
    aid = str(uuid.uuid4())
    assert main(["analyze", "--pose", str(d / "user_pose.json"), "--baseline", str(d / "baseline_pose.json"),
                 "-o", str(out), "--analysis-id", aid]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["status"] == "COMPLETED"
    assert set(printed["phaseScores"]) == {"ADDRESS", "TAKEAWAY", "TOP", "DOWNSWING", "IMPACT", "FINISH",
                                           "WHOLE_SWING"}
    assert "baselineSimilarity" in printed
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    det = json.loads((out / "detail.json").read_text(encoding="utf-8"))
    pose = json.loads((out / "pose.json").read_text(encoding="utf-8"))
    assert schemas.errors(res, "result") == [] and schemas.errors(det, "detail") == []
    assert schemas.errors(pose, "pose") == [] and pose["analysisId"] == aid
    assert res["analysisId"] == aid and res["detailRef"]["key"] == f"results/{aid}/detail.json"
    assert res["poseRef"]["key"] == f"results/{aid}/pose.json"
    base = json.loads((d / "baseline_pose.json").read_text(encoding="utf-8"))
    assert res["baselineComparison"]["baselineAnalysisId"] == base["analysisId"]

    r = d / "render"
    assert main(["render", "--result-dir", str(out), "--video", str(d / "user_synth.mp4"), "-o", str(r),
                 "--height", "320"]) == 0
    capsys.readouterr()
    assert (r / "summary.png").stat().st_size > 10_000
    assert (r / "skeleton.mp4").stat().st_size > 1_000

    # missing baseline file -> warning, not failure (same as the Lambda)
    assert main(["analyze", "--pose", str(d / "user_pose.json"), "--baseline", str(d / "nope.json"),
                 "-o", str(d / "out2")]) == 0
    assert "BASELINE_NOT_FOUND" in json.loads(capsys.readouterr().out)["warnings"]


def test_cli_analyze_failure_exit_code(tmp_path, capsys):
    sw = make_swing(width=160, height=240)
    v = tmp_path / "v.mp4"
    render_video(sw, str(v))
    code = main(["analyze", "--video", str(v), "-o", str(tmp_path / "o"), "--camera-view", "FACE_ON",
                 "--club-type", "IRON", "--max-seconds", "2", "--model", str(tmp_path / "unused.task")])
    assert code == 1
    assert json.loads(capsys.readouterr().out)["errorCode"] == "VIDEO_TOO_LONG"
    assert os.listdir(tmp_path / "o") == ["error.json"]
    # --video needs view and club
    assert main(["analyze", "--video", str(v), "-o", str(tmp_path / "o2")]) == 2


def test_cli_extract_requires_model(tmp_path, capsys):
    sw = make_swing(width=160, height=240)
    v = tmp_path / "v.mp4"
    render_video(sw, str(v))
    os.environ.pop("GOLFSWING_POSE_MODEL", None)
    code = main(["extract", str(v), "-o", str(tmp_path / "p.json"), "--camera-view", "FACE_ON"])
    assert code == 2
    assert "--model" in capsys.readouterr().err


def test_cli_extract_missing_model_file(tmp_path, capsys):
    sw = make_swing(width=160, height=240)
    v = tmp_path / "v.mp4"
    render_video(sw, str(v))
    code = main(["extract", str(v), "-o", str(tmp_path / "p.json"), "--camera-view", "FACE_ON",
                 "--model", str(tmp_path / "missing.task")])
    assert code == 2


def test_quality_gate_judges_only_the_swing():
    from golfswing import constants as C

    sw = make_swing(noise=0.001, seed=31, pre_sec=2.0)
    ev = sw.events
    # wrists hidden for a long time *before* the swing and in the finish -> allowed
    gaps = [(C.L_WRIST, 0, 40), (C.L_WRIST, ev["IMPACT"] + 8, 30), (C.R_WRIST, ev["IMPACT"] + 8, 30)]
    seq, _ = build(make_swing(noise=0.001, seed=31, pre_sec=2.0, gaps=gaps))
    assert seq.events["TOP"] == pytest.approx(ev["TOP"], abs=2)
    # trail wrist hidden around the top (behind the head) -> allowed (< 50 %)
    top_gap = [(C.R_WRIST, ev["TOP"] - 6, 12)]
    build(make_swing(noise=0.001, seed=31, pre_sec=2.0, gaps=top_gap))
    # both wrists gone through the downswing -> LOW_POSE_QUALITY
    down = [(C.L_WRIST, ev["TOP"] - 2, 14), (C.R_WRIST, ev["TOP"] - 2, 14)]
    with pytest.raises(AnalysisError) as e:
        build(make_swing(noise=0.001, seed=31, pre_sec=2.0, gaps=down))
    assert e.value.code in ("LOW_POSE_QUALITY", "SWING_NOT_DETECTED")
