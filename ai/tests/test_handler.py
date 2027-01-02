"""Lambda flow: request message 0.3.x -> storage -> pose/detail/result | error (pipeline.md 1.1, 9)."""

import json
import os
import shutil
import uuid

import pytest

from conftest import build
from golfswing import schemas
from golfswing.cli import main
from golfswing.handler import HandlerConfig, handle_message
from golfswing.request import OutputLocationError
from golfswing.storage import LocalStorage, ObjectNotFound, S3Storage
from golfswing.synthetic import make_swing, render_video
from test_video_extract import FakeDetector

BUCKET = "golf-media-test"


@pytest.fixture(scope="module")
def swing_video(tmp_path_factory):
    sw = make_swing(noise=0.0, width=360, height=640, seed=21)
    path = str(tmp_path_factory.mktemp("v") / "swing.mp4")
    render_video(sw, path)
    return sw, path


def message(aid=None, **over):
    aid = aid or str(uuid.uuid4())
    user, vid = str(uuid.uuid4()), str(uuid.uuid4())
    m = {"schemaVersion": "0.3.1", "analysisId": aid, "videoId": vid, "userId": user,
         "video": {"bucket": BUCKET, "key": f"uploads/{user}/{vid}.mp4", "contentType": "video/mp4"},
         "cameraView": "FACE_ON", "clubType": "IRON", "handedness": {"user": "RIGHT"},
         "requestedAt": "2026-12-28T05:43:30Z", "output": {"bucket": BUCKET, "prefix": f"results/{aid}/"}}
    m.update(over)
    return m


def setup(tmp_path, video_path, msg):
    st = LocalStorage(str(tmp_path / "s3"))
    dest = st.path(BUCKET, msg["video"]["key"])
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copyfile(video_path, dest)
    return st


def results_dir(st, aid):
    d = st.path(BUCKET, f"results/{aid}")
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def read(st, aid, name):
    with open(st.path(BUCKET, f"results/{aid}/{name}"), encoding="utf-8") as f:
        return json.load(f)


CFG = HandlerConfig(media_bucket=BUCKET, model=None, max_receive_count=3)


def test_success_with_baseline(tmp_path, swing_video):
    sw, path = swing_video
    base, _ = build(make_swing(noise=0.001, seed=22))
    msg = message(baseline={"analysisId": base.analysis_id, "bucket": BUCKET,
                            "key": f"results/{base.analysis_id}/pose.json"},
                  reference={"bucket": BUCKET, "key": "references/x/pose.json"})  # 0.2.x leftover ignored
    st = setup(tmp_path, path, msg)
    st.put_bytes(BUCKET, msg["baseline"]["key"], json.dumps(base.to_dict()).encode(), "application/json")
    out = handle_message(json.dumps(msg), st, CFG, detector=FakeDetector(sw))
    aid = msg["analysisId"]
    assert out.status == "COMPLETED", out.error_code
    assert out.files == [f"results/{aid}/pose.json", f"results/{aid}/detail.json", f"results/{aid}/result.json"]
    res, det, pose = read(st, aid, "result.json"), read(st, aid, "detail.json"), read(st, aid, "pose.json")
    assert schemas.errors(res, "result") == [] and schemas.errors(det, "detail") == []
    assert schemas.errors(pose, "pose") == []
    assert res["baselineComparison"]["baselineAnalysisId"] == base.analysis_id
    assert "baseline" in det and res["handedness"] == {"value": "RIGHT", "assumed": False}
    assert res["videoId"] == msg["videoId"] and pose["analysisId"] == aid
    assert res["summary"]["overallScore"] is not None
    # the new pose.json is usable as the next baseline
    msg2 = message(baseline={"analysisId": aid, "bucket": BUCKET, "key": f"results/{aid}/pose.json"})
    st2_video = st.path(BUCKET, msg2["video"]["key"])
    os.makedirs(os.path.dirname(st2_video), exist_ok=True)
    shutil.copyfile(path, st2_video)
    out2 = handle_message(msg2, st, CFG, detector=FakeDetector(sw))
    res2 = read(st, msg2["analysisId"], "result.json")
    assert out2.status == "COMPLETED"
    assert res2["baselineComparison"]["similarityScore"] == pytest.approx(100.0)
    assert all(c["diff"] in (0, None) for c in res2["baselineComparison"]["checks"])


def test_missing_baseline_and_handedness_are_warnings(tmp_path, swing_video):
    sw, path = swing_video
    bid = str(uuid.uuid4())
    msg = message(baseline={"analysisId": bid, "bucket": BUCKET, "key": f"results/{bid}/pose.json"})
    del msg["handedness"]
    st = setup(tmp_path, path, msg)
    out = handle_message(msg, st, CFG, detector=FakeDetector(sw))
    assert out.status == "COMPLETED"
    res = read(st, msg["analysisId"], "result.json")
    codes = [w["code"] for w in res["warnings"]]
    assert "BASELINE_NOT_FOUND" in codes and "HANDEDNESS_ASSUMED" in codes
    assert res["handedness"] == {"value": "RIGHT", "assumed": True}
    assert "baselineComparison" not in res


@pytest.mark.parametrize("mutate,code", [
    (lambda m: m.update(schemaVersion="0.2.0"), "INVALID_REQUEST"),
    (lambda m: m.update(schemaVersion="0.4.0"), "INVALID_REQUEST"),
    (lambda m: m.update(cameraView="SIDE"), "INVALID_REQUEST"),
    (lambda m: m["video"].update(bucket="other-bucket"), "INVALID_REQUEST"),
    (lambda m: m["video"].update(key="references/a/b.mp4"), "INVALID_REQUEST"),
    (lambda m: m.update(baseline={"analysisId": str(uuid.uuid4()), "bucket": BUCKET,
                                  "key": f"results/{uuid.uuid4()}/pose.json"}), "INVALID_REQUEST"),
    (lambda m: m.update(baseline={"analysisId": m["analysisId"], "bucket": BUCKET,
                                  "key": f"results/{m['analysisId']}/pose.json"}), "INVALID_REQUEST"),
])
def test_invalid_request_writes_error_only(tmp_path, swing_video, mutate, code):
    _, path = swing_video
    msg = message()
    mutate(msg)
    st = LocalStorage(str(tmp_path / "s3"))
    out = handle_message(msg, st, CFG)
    assert out.status == "FAILED" and out.error_code == code
    assert results_dir(st, msg["analysisId"]) == ["error.json"]
    err = read(st, msg["analysisId"], "error.json")
    assert schemas.errors(err, "error") == [] and err["retryable"] is False


@pytest.mark.parametrize("mutate", [
    lambda m: m["output"].update(prefix="results/other/"),
    lambda m: m["output"].update(bucket="other-bucket"),
    lambda m: m.pop("output"),
    lambda m: m.update(analysisId="not-a-uuid"),
])
def test_untrusted_output_writes_nothing(tmp_path, mutate):
    msg = message()
    mutate(msg)
    st = LocalStorage(str(tmp_path / "s3"))
    with pytest.raises(OutputLocationError):
        handle_message(msg, st, CFG)
    assert not os.path.exists(tmp_path / "s3")
    with pytest.raises(OutputLocationError):
        handle_message("{not json", st, CFG)


def test_video_not_found_and_too_large(tmp_path, swing_video):
    _, path = swing_video
    msg = message()
    st = LocalStorage(str(tmp_path / "s3"))
    out = handle_message(msg, st, CFG)
    assert out.error_code == "VIDEO_NOT_FOUND"
    st = setup(tmp_path / "b", path, msg)
    small = HandlerConfig(media_bucket=BUCKET, max_video_bytes=1000)
    out = handle_message(msg, st, small)
    assert out.error_code == "VIDEO_UNSUPPORTED"
    err = read(st, msg["analysisId"], "error.json")
    assert err["detail"]["sizeBytes"] > 1000 and results_dir(st, msg["analysisId"]) == ["error.json"]


def test_video_failure_from_pipeline(tmp_path, swing_video):
    sw, path = swing_video
    msg = message()
    st = setup(tmp_path, path, msg)
    cfg = HandlerConfig(media_bucket=BUCKET, max_video_seconds=1.0)
    out = handle_message(msg, st, cfg, detector=FakeDetector(sw))
    assert out.error_code == "VIDEO_TOO_LONG"
    assert results_dir(st, msg["analysisId"]) == ["error.json"]


class FlakyStorage(LocalStorage):
    def download(self, bucket, key, dest):
        raise ConnectionError("S3 503")


def test_transient_error_retry_and_last_attempt(tmp_path, swing_video):
    _, path = swing_video
    msg = message()
    setup(tmp_path, path, msg)
    st = FlakyStorage(str(tmp_path / "s3"))
    with pytest.raises(ConnectionError):
        handle_message(msg, st, CFG, attempt=1)
    assert results_dir(st, msg["analysisId"]) == []          # SQS retries
    with pytest.raises(ConnectionError):
        handle_message(msg, st, CFG, attempt=3)               # last attempt
    err = read(st, msg["analysisId"], "error.json")
    assert err["errorCode"] == "INTERNAL_ERROR" and err["retryable"] is True and err["attempt"] == 3


def test_processing_timeout(tmp_path, swing_video):
    sw, path = swing_video
    msg = message()
    st = setup(tmp_path, path, msg)
    out = handle_message(msg, st, CFG, remaining_ms=lambda: 5000, detector=FakeDetector(sw))
    assert out.error_code == "PROCESSING_TIMEOUT"
    err = read(st, msg["analysisId"], "error.json")
    assert err["retryable"] is True and schemas.errors(err, "error") == []


def test_cli_handle(tmp_path, swing_video, capsys):
    _, path = swing_video
    msg = message()
    msg["video"]["bucket"] = "elsewhere"
    st = setup(tmp_path, path, msg)
    p = tmp_path / "msg.json"
    p.write_text(json.dumps(msg), encoding="utf-8")
    code = main(["handle", str(p), "--storage-root", str(tmp_path / "s3"), "--media-bucket", BUCKET])
    assert code == 1
    assert json.loads(capsys.readouterr().out)["errorCode"] == "INVALID_REQUEST"
    assert results_dir(st, msg["analysisId"]) == ["error.json"]


# --------------------------------------------------------------------------- S3 adapter

class _ClientError(Exception):
    def __init__(self, code, status):
        self.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}


class FakeS3:
    def __init__(self):
        self.objects = {}

    def head_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise _ClientError("404", 404)
        return {"ContentLength": len(self.objects[(Bucket, Key)])}

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise _ClientError("NoSuchKey", 404)
        data = self.objects[(Bucket, Key)]

        class Body:
            def read(self):
                return data
        return {"Body": Body()}

    def download_file(self, bucket, key, dest):
        if (bucket, key) == ("b", "boom"):
            raise _ClientError("SlowDown", 503)
        with open(dest, "wb") as f:
            f.write(self.get_object(Bucket=bucket, Key=key)["Body"].read())

    def put_object(self, Bucket, Key, Body, ContentType):
        assert ContentType == "application/json"
        self.objects[(Bucket, Key)] = Body


def test_s3_storage_adapter(tmp_path):
    s3 = S3Storage(FakeS3())
    assert s3.head("b", "k") is None
    with pytest.raises(ObjectNotFound):
        s3.get_bytes("b", "k")
    s3.put_bytes("b", "k", b"{}", "application/json")
    assert s3.head("b", "k") == 2 and s3.get_bytes("b", "k") == b"{}"
    s3.download("b", "k", str(tmp_path / "x"))
    assert (tmp_path / "x").read_bytes() == b"{}"
    with pytest.raises(_ClientError):  # transient errors propagate (SQS retry)
        s3.download("b", "boom", str(tmp_path / "y"))
