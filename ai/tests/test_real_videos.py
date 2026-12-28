"""End-to-end regression on the real sample videos (rule-based diagnosis, schema 0.4.0).

Needs the MediaPipe model: GOLFSWING_POSE_MODEL=/path/pose_landmarker_full.task
(otherwise skipped). Videos default to /home/claude/work/videos; override with
GOLFSWING_VIDEO_DIR. Event times were checked frame by frame against the video
(pipeline.md section 13) and allow about +-3 frames.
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
USER_EXPECTED = {          # long address 0.5-5.3 s after a short waggle
    "ADDRESS": (5.10, 5.35),
    "TOP": (6.15, 6.30),
    "IMPACT": (6.50, 6.65),
    "FINISH": (7.00, 7.25),  # held finish pose (v0.3 picked the overhead pass at 6.80 s)
}
PRO_EXPECTED = {           # looped short: cut at 3.6 s, then the complete swing
    "ADDRESS": (4.35, 4.65),
    "TOP": (5.90, 6.15),
    "IMPACT": (6.40, 6.55),
    "FINISH": (6.90, 7.60),
}
# contract example (analysis-result.example.json, measured on the same clip with FINISH at 6.80 s)
EXAMPLE_PHASES = {"ADDRESS": 100, "TAKEAWAY": None, "TOP": 95, "DOWNSWING": None, "IMPACT": 70,
                  "FINISH": 100, "WHOLE_SWING": 100}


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
def user_run(model_path, tmp_path_factory):
    out = tmp_path_factory.mktemp("user")
    res = P.analyze(str(out), analysis_id=str(uuid.uuid4()), video_id=str(uuid.uuid4()),
                    video=_video("user_swing.mp4"), model=model_path, camera_view="FACE_ON",
                    club_type="IRON", handedness="RIGHT")
    return res, out


def test_user_analyze_end_to_end(user_run):
    outcome, out = user_run
    assert outcome.status == "COMPLETED", outcome.error_code
    user = P.load_user_pose(str(out / "pose.json"))
    _check(user, USER_EXPECTED)
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    det = json.loads((out / "detail.json").read_text(encoding="utf-8"))
    assert schemas.errors(res, "result") == [] and schemas.errors(det, "detail") == []
    s = res["summary"]
    assert {p["phaseId"]: p["score"] for p in s["phaseScores"]} == EXAMPLE_PHASES
    assert s["overallScore"] == 89
    assert [t["metricId"] for t in s["topImprovements"]] == ["SPINE_TILT_IMPACT", "PELVIS_SWAY_TOP"]
    checks = {c["metricId"]: c for c in res["checks"]}
    assert checks["SPINE_TILT_IMPACT"]["verdict"] == "NEEDS_WORK"
    assert 0.95 <= checks["FINISH_BALANCE"]["value"] <= 1.15  # held finish (was 0.87 at 6.80 s)
    assert checks["LEAD_ARM_TOP"]["verdict"] == "INFO"


def test_user_self_baseline(user_run, tmp_path):
    """Comparing the swing with its own pose.json: identical values, similarity 100."""
    _, out = user_run
    pose = P.load_user_pose(str(out / "pose.json"))
    raw = (out / "pose.json").read_bytes()
    res = P.analyze(str(tmp_path), analysis_id=str(uuid.uuid4()), video_id=str(uuid.uuid4()), pose=pose,
                    camera_view="FACE_ON", club_type="IRON", handedness="RIGHT", baseline=raw,
                    baseline_analysis_id=pose.analysis_id)
    assert res.status == "COMPLETED"
    r = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    bc = r["baselineComparison"]
    assert bc["similarityScore"] == pytest.approx(100.0)
    assert all(c["diff"] in (0, None) for c in bc["checks"])


def test_pro_screen_recording_segmentation(model_path):
    """Screen-recorded looped short: cut detection + choosing the complete swing."""
    ex = P.extract_sequence(_video("pro_swing.mp4"), model=model_path, camera_view="FACE_ON",
                            club_type="IRON", handedness="RIGHT", crop=PRO_CROP,
                            analysis_id=str(uuid.uuid4()))
    assert ex.stats["cuts"] == [108]  # the loop point of the short (3.6 s)
    assert ex.sequence.detected_ratio > 0.95
    _check(ex.sequence, PRO_EXPECTED)
    assert ex.segmentation.confidence > 0.8
    assert schemas.errors(ex.sequence.to_dict(), "pose") == []
