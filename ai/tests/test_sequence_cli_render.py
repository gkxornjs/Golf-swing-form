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


def test_reference_requires_ids():
    seq, _ = build(make_swing(noise=0.001), kind="REFERENCE")
    doc = seq.to_dict()
    del doc["referenceSwingId"]
    assert schemas.errors(doc, "pose")


def test_from_dict_rejects_major_version(user_seq):
    doc = user_seq.to_dict()
    doc["schemaVersion"] = "1.0.0"
    with pytest.raises(ValueError):
        PoseSequence.from_dict(doc)


def test_cli_synth_compare_render_build_reference(tmp_path, capsys):
    d = tmp_path
    assert main(["synth", "-o", str(d), "--videos"]) == 0
    capsys.readouterr()
    out = d / "out"
    aid = str(uuid.uuid4())
    assert main(["compare", "--user", str(d / "user_pose.json"), "--ref", str(d / "ref_pose.json"),
                 "-o", str(out), "--analysis-id", aid]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["status"] == "COMPLETED"
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    det = json.loads((out / "detail.json").read_text(encoding="utf-8"))
    assert schemas.errors(res, "result") == [] and schemas.errors(det, "detail") == []
    assert res["analysisId"] == aid and res["detailRef"]["key"] == f"results/{aid}/detail.json"

    r = d / "render"
    assert main(["render", "--user-pose", str(d / "user_pose.json"), "--ref-pose", str(d / "ref_pose.json"),
                 "--result-dir", str(out), "--user-video", str(d / "user_synth.mp4"),
                 "--ref-video", str(d / "ref_synth.mp4"), "-o", str(r), "--height", "320"]) == 0
    capsys.readouterr()
    assert (r / "metrics.png").stat().st_size > 10_000
    assert (r / "side_by_side.mp4").stat().st_size > 1_000

    # convert the user pose into a reference (no model needed) with manual events
    ev = json.loads((d / "user_pose.json").read_text(encoding="utf-8"))["phases"]["events"]
    ev_txt = ",".join(f"{k}={v}" for k, v in ev.items())
    assert main(["build-reference", "--pose", str(d / "user_pose.json"), "--out-root", str(d / "refs"),
                 "--club-type", "WEDGE", "--events", ev_txt]) == 0
    seed = json.loads(capsys.readouterr().out)
    pose_file = d / "refs" / seed["poseKey"]
    doc = json.loads(pose_file.read_text(encoding="utf-8"))
    assert schemas.errors(doc, "pose") == []
    assert doc["kind"] == "REFERENCE" and doc["phases"]["source"] == "MANUAL"
    assert doc["clubType"] == "WEDGE" and seed["sourceVideoKey"] is None
    assert seed["poseKey"] == f"references/{seed['proGolferId']}/{seed['referenceSwingId']}/pose.json"
    assert set(seed) == {"proGolferId", "referenceSwingId", "cameraView", "clubType", "handedness",
                         "poseKey", "sourceVideoKey", "fps", "frameCount", "durationSec",
                         "poseSchemaVersion"}
    assert (pose_file.parent / "seed.json").exists()


def test_cli_compare_camera_mismatch_exit_code(tmp_path, capsys, user_seq, ref_seq):
    up, rp = tmp_path / "u.json", tmp_path / "r.json"
    user_seq.save(str(up))
    ref_seq.save(str(rp))
    code = main(["compare", "--user", str(up), "--ref", str(rp), "-o", str(tmp_path / "o"),
                 "--camera-view", "DOWN_THE_LINE"])
    assert code == 1
    assert json.loads(capsys.readouterr().out)["errorCode"] == "CAMERA_VIEW_MISMATCH"
    assert os.listdir(tmp_path / "o") == ["error.json"]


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
