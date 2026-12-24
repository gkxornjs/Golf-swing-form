"""End-to-end regression on the two real sample videos.

Needs the MediaPipe model: GOLFSWING_POSE_MODEL=/path/pose_landmarker_full.task
(otherwise skipped). Videos default to /home/claude/work/videos; override with
GOLFSWING_VIDEO_DIR. Expected event times were checked frame by frame against the
video (pipeline.md section 13) and allow about +-3 frames.
"""

import json
import os
import uuid

import pytest

from golfswing import pipeline as P
from golfswing import schemas
from golfswing.video_io import Crop

VIDEO_DIR = os.environ.get("GOLFSWING_VIDEO_DIR", "/home/claude/work/videos")
PRO_CROP = Crop(40, 200, 860, 1340)  # video area of the screen recording (see README)

# seconds (inclusive ranges)
PRO_EXPECTED = {           # looped short: cut at 3.6 s, then the complete swing
    "ADDRESS": (4.35, 4.65),
    "TOP": (5.90, 6.15),
    "IMPACT": (6.40, 6.55),
    "FINISH": (7.10, 7.50),
}
USER_EXPECTED = {          # long address 0.5-5.3 s after a short waggle
    "ADDRESS": (5.10, 5.35),
    "TOP": (6.15, 6.30),
    "IMPACT": (6.50, 6.65),
    "FINISH": (6.75, 6.95),
}


def _video(name):
    p = os.path.join(VIDEO_DIR, name)
    if not os.path.isfile(p):
        pytest.skip(f"{p} not available")
    return p


def _check(seq, expected):
    for ev, (lo, hi) in expected.items():
        t = float(seq.times[seq.events[ev]])
        assert lo <= t <= hi, f"{ev} at {t:.3f}s, expected {lo}-{hi}"


@pytest.fixture(scope="module")
def pro_ref(model_path, tmp_path_factory):
    ex = P.extract_sequence(_video("pro_swing.mp4"), model=model_path, kind="REFERENCE",
                            camera_view="FACE_ON", club_type="IRON", handedness="RIGHT",
                            crop=PRO_CROP, pro_golfer_id=str(uuid.uuid4()),
                            reference_swing_id=str(uuid.uuid4()))
    path = tmp_path_factory.mktemp("ref") / "pose.json"
    ex.sequence.save(str(path))
    return ex, path


def test_pro_reference_without_manual_window(pro_ref):
    ex, path = pro_ref
    assert ex.stats["cuts"] == [108]  # the loop point of the short (3.6 s)
    assert ex.sequence.detected_ratio > 0.95
    _check(ex.sequence, PRO_EXPECTED)
    assert ex.segmentation.confidence > 0.8
    assert schemas.errors(json.loads(path.read_text(encoding="utf-8")), "pose") == []


def test_user_compare_end_to_end(model_path, pro_ref, tmp_path):
    _, ref_path = pro_ref
    out = P.analyze(str(tmp_path / "out"), analysis_id=str(uuid.uuid4()), video_id=str(uuid.uuid4()),
                    ref_path=str(ref_path), user_video=_video("user_swing.mp4"), model=model_path,
                    camera_view="FACE_ON", club_type="IRON", handedness="RIGHT")
    assert out.status == "COMPLETED", out.error_code
    user = P.load_user_pose(str(tmp_path / "out" / "pose.json"))
    _check(user, USER_EXPECTED)
    res = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    det = json.loads((tmp_path / "out" / "detail.json").read_text(encoding="utf-8"))
    assert schemas.errors(res, "result") == [] and schemas.errors(det, "detail") == []
    assert 30 <= res["summary"]["overallScore"] <= 85
