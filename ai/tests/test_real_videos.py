"""End-to-end on the real sample videos. Needs the MediaPipe model:
GOLFSWING_POSE_MODEL=/path/pose_landmarker_full.task (otherwise skipped).
Videos default to /home/claude/work/videos; override with GOLFSWING_VIDEO_DIR."""

import json
import os
import uuid

import pytest

from golfswing import pipeline as P
from golfswing import schemas
from golfswing.video_io import Crop

VIDEO_DIR = os.environ.get("GOLFSWING_VIDEO_DIR", "/home/claude/work/videos")
PRO_CROP = Crop(40, 200, 860, 1340)  # video area of the screen recording (see README)


def _video(name):
    p = os.path.join(VIDEO_DIR, name)
    if not os.path.isfile(p):
        pytest.skip(f"{p} not available")
    return p


def test_real_user_and_pro_compare(model_path, tmp_path):
    user = _video("user_swing.mp4")
    pro = _video("pro_swing.mp4")
    ex_ref = P.extract_sequence(pro, model=model_path, kind="REFERENCE", camera_view="FACE_ON",
                                club_type="IRON", crop=PRO_CROP, pro_golfer_id=str(uuid.uuid4()),
                                reference_swing_id=str(uuid.uuid4()))
    assert ex_ref.sequence.detected_ratio > 0.9
    ref_path = tmp_path / "ref.json"
    ex_ref.sequence.save(str(ref_path))
    assert schemas.errors(json.loads(ref_path.read_text(encoding="utf-8")), "pose") == []
    out = P.analyze(str(tmp_path / "out"), analysis_id=str(uuid.uuid4()), video_id=str(uuid.uuid4()),
                    ref_path=str(ref_path), user_video=user, model=model_path,
                    camera_view="FACE_ON", club_type="IRON", handedness="RIGHT")
    assert out.status == "COMPLETED", out.error_code
    res = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert schemas.errors(res, "result") == []
    # the real full swing is in the last ~3 s of the user clip
    top_t = next(e["userTimeSec"] for e in res["summary"]["events"] if e["event"] == "TOP")
    assert top_t > 4.0
