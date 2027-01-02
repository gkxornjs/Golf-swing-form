import numpy as np
import pytest

from golfswing import constants as C
from golfswing import features as Fe


def pose_px(points: dict[int, tuple[float, float]], W=1000, H=1000):
    """Build a 1-frame image-normalized pose from pixel coords (y down)."""
    img = np.full((1, 13, 2), np.nan)
    for j, (x, y) in points.items():
        img[0, j] = [x / W, y / H]
    return img


BASE = {
    C.NOSE: (500, 250),
    C.L_SHOULDER: (560, 300), C.R_SHOULDER: (440, 300),
    C.L_HIP: (530, 500), C.R_HIP: (470, 500),
    C.L_KNEE: (535, 650), C.R_KNEE: (465, 650),
    C.L_ANKLE: (540, 800), C.R_ANKLE: (460, 800),
    C.L_ELBOW: (560, 400), C.L_WRIST: (560, 500),
    C.R_ELBOW: (440, 400), C.R_WRIST: (540, 400),
}


def metrics(points, view="FACE_ON", hand="RIGHT", W=1000, H=1000):
    return {k: float(v[0]) for k, v in
            Fe.compute_metrics(pose_px(points, W, H), W, H, 200.0, hand, view, 0).items()}


def test_metric_sets_per_view():
    assert set(Fe.metrics_for_view("FACE_ON")) == {
        "LEAD_ARM_ANGLE", "SPINE_SIDE_BEND", "SHOULDER_TILT", "SHOULDER_TURN_EST", "HIP_TURN_EST",
        "LEAD_KNEE_FLEX", "TRAIL_KNEE_FLEX", "PELVIS_SWAY", "HEAD_SWAY", "HEAD_LIFT",
        "PELVIS_STANCE_POSITION"}
    assert set(Fe.metrics_for_view("DOWN_THE_LINE")) == {
        "LEAD_ARM_ANGLE", "SPINE_FORWARD_BEND", "LEAD_KNEE_FLEX", "TRAIL_KNEE_FLEX", "PELVIS_THRUST",
        "HEAD_LIFT"}


def test_series_ids_match_result_schema_enum():
    from golfswing import schemas

    enum = schemas.result_schema()["$defs"]["seriesId"]["enum"]
    assert set(Fe.SERIES) == set(enum)


def test_straight_and_bent_lead_arm():
    m = metrics(BASE)
    assert m["LEAD_ARM_ANGLE"] == pytest.approx(180.0)
    bent = {**BASE, **{C.L_WRIST: (660, 400)}}  # 90 degrees at the elbow
    assert metrics(bent)["LEAD_ARM_ANGLE"] == pytest.approx(90.0)
    # the trail (right) arm is used for a left-handed golfer
    assert metrics(BASE, hand="LEFT")["LEAD_ARM_ANGLE"] == pytest.approx(90.0)


def test_angles_use_pixel_space_not_normalized():
    # 45 deg in pixels on a non-square frame; normalized coords would distort it
    W, H = 720, 1280
    pts = dict(BASE)
    pts[C.L_SHOULDER], pts[C.L_ELBOW], pts[C.L_WRIST] = (300, 300), (300, 500), (500, 300)
    assert metrics(pts, W=W, H=H)["LEAD_ARM_ANGLE"] == pytest.approx(45.0)


def test_spine_side_bend_sign_toward_trail():
    # right-handed face-on: target is image +x, trail is -x
    lean = {**BASE, **{C.L_SHOULDER: (460, 300), C.R_SHOULDER: (340, 300)}}
    m = metrics(lean)
    assert m["SPINE_SIDE_BEND"] > 0
    assert m["SPINE_SIDE_BEND"] == pytest.approx(np.degrees(np.arctan2(100, 200)))


def test_shoulder_tilt_positive_when_lead_low():
    tilt = {**BASE, **{C.L_SHOULDER: (560, 360)}}
    assert metrics(tilt)["SHOULDER_TILT"] == pytest.approx(np.degrees(np.arctan2(60, 120)))


def test_knee_flex():
    flex = {**BASE, **{C.L_KNEE: (630, 650)}}
    assert metrics(flex)["LEAD_KNEE_FLEX"] > 20
    assert metrics(BASE)["TRAIL_KNEE_FLEX"] < 5


def test_turn_and_sway_relative_to_address():
    W = H = 1000
    a = pose_px(BASE)
    turned = {**BASE, **{C.L_SHOULDER: (530, 300), C.R_SHOULDER: (470, 300),
                           C.L_HIP: (550, 500), C.R_HIP: (490, 500), C.NOSE: (480, 250)}}
    img = np.concatenate([a, a, a, pose_px(turned)])
    m = Fe.compute_metrics(img, W, H, 200.0, "RIGHT", "FACE_ON", address=1)  # +-1 frame average
    assert m["SHOULDER_TURN_EST"][3] == pytest.approx(60.0)  # width 60/120 -> arccos(0.5)
    assert m["HIP_TURN_EST"][3] == pytest.approx(0.0)
    assert m["PELVIS_SWAY"][3] == pytest.approx(20 / 200)  # pelvis moved +20px toward target
    assert m["HEAD_SWAY"][3] == pytest.approx(-20 / 200)


def test_canonical_mapping_mirrors_left_handed():
    body = np.zeros((1, 13, 2))
    body[0, C.R_SHOULDER] = [-0.4, 1.0]  # lead shoulder of a left-hander, target -x
    canon = Fe.canonical_body(body, "LEFT", -1.0)
    assert np.allclose(canon[0, C.L_SHOULDER], [0.4, 1.0])
    back = Fe.from_canonical(canon, "LEFT", -1.0)
    assert np.allclose(back, body)


def test_target_sign():
    P = pose_px(BASE) * 1000
    P[..., 1] *= -1
    assert Fe.target_sign(P, "RIGHT", "FACE_ON", 0) == 1.0
    assert Fe.target_sign(P, "LEFT", "FACE_ON", 0) == -1.0


def test_head_lift_and_pelvis_stance_position():
    W = H = 1000
    a = pose_px(BASE)
    up = {**BASE, **{C.NOSE: (500, 230), C.L_HIP: (560, 500), C.R_HIP: (500, 500)}}
    img = np.concatenate([a, a, a, pose_px(up)])
    m = Fe.compute_series(img, W, H, 200.0, "RIGHT", "FACE_ON", address=1)
    assert m["HEAD_LIFT"][3] == pytest.approx(20 / 200)  # nose 20px higher -> +0.1 torso
    # pelvis centre x 500 at address: trail ankle 460, lead ankle 540 -> 0.5; later 530 -> 0.875
    assert m["PELVIS_STANCE_POSITION"][0] == pytest.approx(0.5)
    assert m["PELVIS_STANCE_POSITION"][3] == pytest.approx(70 / 80)
    # left-handed golfer: lead = right ankle, so the same pelvis is measured from the other side
    ml = Fe.compute_series(img, W, H, 200.0, "LEFT", "FACE_ON", address=1)
    assert ml["PELVIS_STANCE_POSITION"][3] == pytest.approx(1 - 70 / 80)
    assert set(Fe.series_joints("PELVIS_STANCE_POSITION", "RIGHT")) == {C.L_HIP, C.R_HIP, C.L_ANKLE, C.R_ANKLE}
    assert Fe.series_joints("LEAD_ARM_ANGLE", "LEFT") == [C.R_SHOULDER, C.R_ELBOW, C.R_WRIST]
