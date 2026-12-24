import json
import os
import shutil
import uuid

import numpy as np
import pytest

from golfswing import constants as C
from golfswing import pipeline as P
from golfswing import schemas
from golfswing.errors import AnalysisError
from golfswing.pose_extract import extract_raw, model_name
from golfswing.synthetic import SwingSpec, make_swing, render_video
from golfswing.video_io import Crop, check_video_limits, frame_stride, iter_frames, probe_video

BORDER = (40, 100, 120, 160)  # left, top, right, bottom "phone UI" around the content


class FakeDetector:
    """Returns the synthetic landmarks of the frame nearest to the timestamp,
    in coordinates normalized to the frame it receives (= crop region)."""

    extractor = {"pipelineVersion": "test", "mediapipeVersion": "fake", "model": "fake"}

    def __init__(self, sw, content=None, full=None):
        self.sw = sw
        self.content = content  # (x, y, w, h) of the drawn content in the full frame
        self.full = full        # (W, H) of the full frame when no crop is used
        self.shapes = []
        self.ts = []

    def detect(self, rgb, timestamp_ms):
        self.shapes.append(rgb.shape)
        self.ts.append(timestamp_ms)
        i = int(np.argmin(np.abs(self.sw.times * 1000 - timestamp_ms)))
        if not self.sw.detected[i]:
            return None
        xy = self.sw.image[i].copy()
        if self.full is not None:  # uncropped: content-normalized -> full-frame-normalized
            cx, cy, cw, ch = self.content
            W, H = self.full
            xy = np.stack([(cx + xy[:, 0] * cw) / W, (cy + xy[:, 1] * ch) / H], axis=1)
        out = np.zeros((33, 3))
        out[C.MEDIAPIPE_INDICES, :2] = xy
        out[C.MEDIAPIPE_INDICES, 2] = self.sw.visibility[i]
        return out

    def close(self):
        pass


@pytest.fixture(scope="module")
def screen_video(tmp_path_factory):
    """A 'screen recording': content 360x640 with UI borders, several swings."""
    sw = make_swing(swings=[SwingSpec(top_deg=-90, finish_deg=90), SwingSpec(top_deg=-155),
                            SwingSpec(top_deg=-100)], continuous=True, noise=0.0,
                    width=360, height=640, seed=7)
    path = str(tmp_path_factory.mktemp("vid") / "screen.mp4")
    render_video(sw, path, border=BORDER)
    return sw, path


def test_probe_and_limits(screen_video):
    sw, path = screen_video
    info = probe_video(path)
    l, t, r, b = BORDER
    assert (info.width, info.height) == (360 + l + r, 640 + t + b)
    assert info.source_fps == pytest.approx(30.0)
    assert check_video_limits(info) == pytest.approx(len(sw.times) / 30.0, abs=0.05)
    with pytest.raises(AnalysisError) as e:
        check_video_limits(info, max_seconds=2.0)
    assert e.value.code == "VIDEO_TOO_LONG"
    with pytest.raises(AnalysisError) as e:
        check_video_limits(info, start=1.0, end=2.0)
    assert e.value.code == "VIDEO_TOO_SHORT"


def test_missing_and_corrupt_files(tmp_path):
    with pytest.raises(AnalysisError) as e:
        probe_video(str(tmp_path / "nope.mp4"))
    assert e.value.code == "VIDEO_NOT_FOUND"
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video" * 100)
    with pytest.raises(AnalysisError) as e:
        probe_video(str(bad))
    assert e.value.code == "VIDEO_DECODE_FAILED"


def test_frame_stride():
    assert frame_stride(30.0) == 1
    assert frame_stride(29.97) == 1
    assert frame_stride(59.94) == 2
    assert frame_stride(120.0) == 4


@pytest.mark.parametrize("backend", ["opencv", "ffmpeg"])
def test_crop_trim_and_backends(screen_video, backend):
    if backend == "ffmpeg" and not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    sw, path = screen_video
    info = probe_video(path)
    l, t, _, _ = BORDER
    crop = Crop(l, t, 360, 640)
    frames = list(iter_frames(info, crop=crop, start=1.0, end=2.0, backend=backend))
    assert 29 <= len(frames) <= 31
    assert frames[0].time_sec == pytest.approx(1.0, abs=0.04)
    assert frames[0].rgb.shape == (640, 360, 3)
    # the crop removed the dark UI border: corners are the green content colour
    assert frames[0].rgb[0, 0, 1] > 80
    assert [f.index for f in frames] == list(range(len(frames)))


def test_crop_validation():
    assert Crop.parse("10,20,30,40") == Crop(10, 20, 30, 40)
    with pytest.raises(ValueError):
        Crop.parse("1,2,3")
    with pytest.raises(ValueError):
        Crop(0, 0, 100, 100).validate(50, 50)


def test_downscale_long_side(screen_video):
    _, path = screen_video
    info = probe_video(path)
    fr = next(iter(iter_frames(info, max_long_side=400)))
    assert max(fr.rgb.shape[:2]) == 400


def test_extract_maps_crop_back_to_full_frame(screen_video):
    sw, path = screen_video
    info = probe_video(path)
    l, t, r, b = BORDER
    det = FakeDetector(sw)
    raw, stats = extract_raw(info, det, crop=Crop(l, t, 360, 640))
    assert stats.frames == len(sw.times) and stats.detected == stats.frames
    assert all(s == (640, 360, 3) for s in det.shapes)
    assert det.ts == sorted(set(det.ts))  # strictly increasing timestamps
    W, H = info.width, info.height
    expect_x = (l + sw.image[..., 0] * 360) / W
    expect_y = (t + sw.image[..., 1] * 640) / H
    assert np.allclose(raw.image[..., 0], expect_x, atol=1e-6)
    assert np.allclose(raw.image[..., 1], expect_y, atol=1e-6)


def test_extract_sequence_selects_full_swing_and_validates(screen_video, tmp_path):
    sw, path = screen_video
    l, t, r, b = BORDER
    ex = P.extract_sequence(path, detector=FakeDetector(sw), kind="REFERENCE", camera_view="FACE_ON",
                            club_type="IRON", crop=Crop(l, t, 360, 640),
                            pro_golfer_id=str(uuid.uuid4()), reference_swing_id=str(uuid.uuid4()))
    seq = ex.sequence
    for k in ("ADDRESS", "TOP", "IMPACT"):
        assert abs(seq.events[k] - sw.events[k]) <= 2
    assert ex.segmentation.confidence > 0.8
    doc = seq.to_dict()
    assert schemas.errors(doc, "pose") == []
    assert doc["video"]["width"] == 360 + l + r
    assert doc["extractor"]["model"] == "fake"
    # body scale is in full-frame pixels: torso = 0.17 * content height
    assert seq.scale == pytest.approx(0.17 * 640, rel=0.03)


def test_extract_manual_window(screen_video):
    sw, path = screen_video
    l, t, _, _ = BORDER
    s = sw.times[sw.events["ADDRESS"]] - 0.4
    e = sw.times[sw.events["FINISH"]] + 0.3
    ex = P.extract_sequence(path, detector=FakeDetector(sw), camera_view="FACE_ON",
                            crop=Crop(l, t, 360, 640), start=s, end=e, analysis_id=str(uuid.uuid4()))
    seq = ex.sequence
    assert seq.times[0] == pytest.approx(s, abs=0.04)
    top_t = seq.times[seq.events["TOP"]]
    assert top_t == pytest.approx(sw.times[sw.events["TOP"]], abs=0.07)


def test_pose_not_detected(screen_video):
    sw, path = screen_video
    sw2 = make_swing(swings=[SwingSpec(top_deg=-90, finish_deg=90), SwingSpec(top_deg=-155),
                             SwingSpec(top_deg=-100)], continuous=True, noise=0.0,
                     width=360, height=640, undetected=[(0, len(sw.times) // 2)])
    with pytest.raises(AnalysisError) as e:
        P.extract_sequence(path, detector=FakeDetector(sw2), camera_view="FACE_ON",
                           crop=Crop(BORDER[0], BORDER[1], 360, 640), analysis_id=str(uuid.uuid4()))
    assert e.value.code == "POSE_NOT_DETECTED"


def test_low_pose_quality(tmp_path):
    sw = make_swing(noise=0.0, width=320, height=480, gaps=[(C.L_WRIST, 10, 60)])
    path = str(tmp_path / "v.mp4")
    render_video(sw, path)
    with pytest.raises(AnalysisError) as e:
        P.extract_sequence(path, detector=FakeDetector(sw), camera_view="FACE_ON",
                           analysis_id=str(uuid.uuid4()))
    assert e.value.code == "LOW_POSE_QUALITY"


def test_model_name():
    assert model_name("/m/pose_landmarker_full.task") == "pose_landmarker_full"


def test_analyze_from_video_writes_result(screen_video, tmp_path, ref_seq):
    sw, path = screen_video
    ref_path = tmp_path / "ref.json"
    ref_seq.save(str(ref_path))
    aid = str(uuid.uuid4())
    out = P.analyze(str(tmp_path / "out"), analysis_id=aid, video_id=str(uuid.uuid4()),
                    ref_path=str(ref_path), user_video=path, detector=FakeDetector(sw),
                    camera_view="FACE_ON", crop=Crop(BORDER[0], BORDER[1], 360, 640))
    assert out.status == "COMPLETED"
    res = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert schemas.errors(res, "result") == []
    assert "HANDEDNESS_ASSUMED" in {w["code"] for w in res["warnings"]}
    assert out.segmentation["confidence"] > 0.5


def test_analyze_failure_writes_only_error(screen_video, tmp_path, ref_seq):
    sw, path = screen_video
    ref_path = tmp_path / "ref.json"
    ref_seq.save(str(ref_path))
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "result.json").write_text("{}")  # stale file from an earlier run
    aid = str(uuid.uuid4())
    out = P.analyze(str(out_dir), analysis_id=aid, video_id=str(uuid.uuid4()),
                    ref_path=str(ref_path), user_video=path, detector=FakeDetector(sw),
                    camera_view="FACE_ON", max_seconds=3.0)
    assert out.status == "FAILED" and out.error_code == "VIDEO_TOO_LONG"
    assert sorted(os.listdir(out_dir)) == ["error.json"]
    err = json.loads((out_dir / "error.json").read_text(encoding="utf-8"))
    assert schemas.errors(err, "error") == []
    assert err["referenceSwingId"] == ref_seq.reference_swing_id


@pytest.mark.parametrize("content,code", [
    (None, "REFERENCE_NOT_FOUND"),
    ("{not json", "REFERENCE_INVALID"),
    (json.dumps({"schemaVersion": "9.0.0"}), "REFERENCE_INVALID"),
])
def test_reference_errors(tmp_path, user_seq, content, code):
    ref = tmp_path / "ref.json"
    if content is not None:
        ref.write_text(content)
    up = tmp_path / "user.json"
    user_seq.save(str(up))
    out = P.analyze(str(tmp_path / "o"), analysis_id=user_seq.analysis_id, video_id=str(uuid.uuid4()),
                    ref_path=str(ref), user_pose=str(up))
    assert out.error_code == code
    err = json.loads((tmp_path / "o" / "error.json").read_text(encoding="utf-8"))
    assert schemas.errors(err, "error") == []
