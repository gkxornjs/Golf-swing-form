import os
import sys
import uuid

import pytest

AI_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if AI_DIR not in sys.path:
    sys.path.insert(0, AI_DIR)

from golfswing import PIPELINE_VERSION  # noqa: E402
from golfswing.sequence import build_sequence, raw_from_synthetic  # noqa: E402
from golfswing.synthetic import SwingSpec, make_swing  # noqa: E402

EXTRACTOR = {"pipelineVersion": PIPELINE_VERSION, "mediapipeVersion": "test", "model": "synthetic"}


def build(sw, kind="USER", view="FACE_ON", club="IRON", hand="RIGHT", **kw):
    ids = {}
    if kind == "USER":
        ids["analysis_id"] = str(uuid.uuid4())
    else:
        ids["pro_golfer_id"] = str(uuid.uuid4())
        ids["reference_swing_id"] = str(uuid.uuid4())
    ids.update(kw)
    return build_sequence(raw_from_synthetic(sw), kind=kind, camera_view=view, club_type=club,
                          handedness=hand, extractor=dict(EXTRACTOR), **ids)


@pytest.fixture
def user_seq():
    seq, _ = build(make_swing(noise=0.002, waggle_sec=1.0, seed=11))
    return seq


@pytest.fixture
def ref_seq():
    sw = make_swing(swings=[SwingSpec(backswing_sec=0.9, downswing_sec=0.25, top_deg=-160)],
                    width=1080, height=1920, noise=0.001, seed=12)
    seq, _ = build(sw, kind="REFERENCE")
    return seq


@pytest.fixture(scope="session")
def model_path():
    p = os.environ.get("GOLFSWING_POSE_MODEL")
    if not p or not os.path.isfile(p):
        pytest.skip("GOLFSWING_POSE_MODEL not set (MediaPipe .task model unavailable)")
    return p
