"""Message handler = one Lambda invocation (pipeline.md 1, 1.1, 9).

``handle_message`` takes an SQS body (analysis-request 0.3.x) and a Storage
(S3Storage in Lambda, LocalStorage locally/tests):
  1. parse + validate (request.parse_request)       untrusted output -> raise, write nothing
  2. HeadObject(video): missing -> VIDEO_NOT_FOUND, > MAX_VIDEO_BYTES -> VIDEO_UNSUPPORTED
  3. download video to a temp dir, read baseline pose.json (missing -> warning only)
  4. pipeline.analyze -> {prefix}pose.json, detail.json, result.json | error.json
Transient errors (anything that is not an AnalysisError) are re-raised for SQS retry;
on the last attempt (ApproximateReceiveCount >= MAX_RECEIVE_COUNT) error.json
INTERNAL_ERROR (retryable) is written first. Less than 10 s of remaining time at a
stage boundary -> PROCESSING_TIMEOUT.

``lambda_handler`` is the AWS entry point (environment: S3_MEDIA_BUCKET,
MAX_VIDEO_BYTES, MAX_VIDEO_SECONDS, MAX_RECEIVE_COUNT, GOLFSWING_POSE_MODEL,
GOLFSWING_CONTRACTS_DIR or GOLFSWING_RULES_CATALOG).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import dataclass
from typing import Any, Callable

from golfswing import PIPELINE_VERSION
from golfswing import constants as C
from golfswing import pipeline as P
from golfswing.errors import AnalysisError
from golfswing.request import OutputLocationError, parse_output, parse_request
from golfswing.result_writer import error_doc, write_error
from golfswing.storage import ObjectNotFound, Storage, StorageSink

log = logging.getLogger("golfswing")
MIN_REMAINING_MS = 10_000


@dataclass
class HandlerConfig:
    media_bucket: str | None
    model: str | None = None
    max_video_bytes: int = C.MAX_VIDEO_BYTES
    max_video_seconds: float = C.MAX_VIDEO_SECONDS
    max_receive_count: int | None = None
    catalog: str | None = None

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "HandlerConfig":
        e = os.environ if env is None else env
        mrc = e.get("MAX_RECEIVE_COUNT")
        return cls(media_bucket=e.get("S3_MEDIA_BUCKET"), model=e.get("GOLFSWING_POSE_MODEL"),
                   max_video_bytes=int(e.get("MAX_VIDEO_BYTES", C.MAX_VIDEO_BYTES)),
                   max_video_seconds=float(e.get("MAX_VIDEO_SECONDS", C.MAX_VIDEO_SECONDS)),
                   max_receive_count=int(mrc) if mrc else None, catalog=e.get("GOLFSWING_RULES_CATALOG"))


def handle_message(body: Any, storage: Storage, config: HandlerConfig, *, attempt: int = 1,
                   remaining_ms: Callable[[], int] | None = None, detector: Any = None) -> P.AnalyzeOutcome:
    t0 = time.perf_counter()
    if isinstance(body, (bytes, str)):
        try:
            body = json.loads(body)
        except ValueError as e:
            log.error(json.dumps({"stage": "request", "error": "BODY_NOT_JSON"}))
            raise OutputLocationError("body is not JSON") from e
    try:
        aid, out_bucket, out_prefix = parse_output(body, config.media_bucket)
    except OutputLocationError as e:
        log.error(json.dumps({"stage": "request", "error": "OUTPUT_LOCATION_UNTRUSTED", "reason": str(e)}))
        raise
    try:
        req, _assumed = parse_request(body, config.media_bucket)
    except AnalysisError as e:
        doc = error_doc(aid, e, processing_ms=int((time.perf_counter() - t0) * 1000),
                        pipeline={"pipelineVersion": PIPELINE_VERSION}, attempt=attempt)
        P.log_stage("failed", t0, errorCode=e.code)
        return P.AnalyzeOutcome("FAILED", [write_error(StorageSink(storage, out_bucket, out_prefix), doc)],
                                error_code=e.code)

    sink = StorageSink(storage, req.output_bucket, req.output_prefix)

    def checkpoint() -> None:
        if remaining_ms is not None and remaining_ms() < MIN_REMAINING_MS:
            raise AnalysisError("PROCESSING_TIMEOUT", detail={"remainingMs": int(remaining_ms())})

    def fail(err: AnalysisError) -> P.AnalyzeOutcome:
        doc = error_doc(req.analysis_id, err, video_id=req.video_id,
                        baseline_analysis_id=req.baseline_analysis_id,
                        processing_ms=int((time.perf_counter() - t0) * 1000),
                        pipeline={"pipelineVersion": PIPELINE_VERSION}, attempt=attempt)
        return P.AnalyzeOutcome("FAILED", [write_error(sink, doc)], error_code=err.code)

    last_attempt = config.max_receive_count is not None and attempt >= config.max_receive_count
    tmp = tempfile.mkdtemp(prefix="golfswing-")
    try:
        try:
            size = storage.head(req.video.bucket, req.video.key)
            if size is None:
                return fail(AnalysisError("VIDEO_NOT_FOUND"))
            if size > config.max_video_bytes:
                return fail(AnalysisError("VIDEO_UNSUPPORTED", detail={
                    "sizeBytes": size, "maxSizeBytes": config.max_video_bytes}))
            checkpoint()
            ext = os.path.splitext(req.video.key)[1] or ".mp4"
            video_path = os.path.join(tmp, "video" + ext)
            try:
                storage.download(req.video.bucket, req.video.key, video_path)
            except ObjectNotFound:
                return fail(AnalysisError("VIDEO_NOT_FOUND"))
            baseline_raw = None
            if req.baseline is not None:
                try:
                    baseline_raw = storage.get_bytes(req.baseline.bucket, req.baseline.key)
                except ObjectNotFound:
                    baseline_raw = None  # -> BASELINE_NOT_FOUND warning, diagnosis continues
            P.log_stage("download", t0, sizeBytes=size, baseline=req.baseline is not None)
        except AnalysisError as e:
            return fail(e)
        except Exception:
            if last_attempt:
                fail(AnalysisError("INTERNAL_ERROR", detail={"stage": "download"}))
            raise
        if config.model is None and detector is None:
            raise RuntimeError("GOLFSWING_POSE_MODEL is not set")
        try:
            return P.analyze(
                sink, analysis_id=req.analysis_id, video_id=req.video_id, camera_view=req.camera_view,
                club_type=req.club_type, handedness=req.handedness, video=video_path,
                baseline=baseline_raw, baseline_requested=req.baseline is not None,
                baseline_analysis_id=req.baseline_analysis_id, model=config.model, detector=detector,
                max_seconds=config.max_video_seconds, prefix=req.output_prefix, catalog=config.catalog,
                started_at=t0, checkpoint=checkpoint, attempt=attempt, reraise_internal=False)
        except Exception:
            if last_attempt:
                fail(AnalysisError("INTERNAL_ERROR", detail={"stage": "analyze"}))
            raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def lambda_handler(event: dict, context: Any) -> dict:  # pragma: no cover - AWS entry point
    from golfswing.storage import S3Storage

    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(message)s")
    rec = event["Records"][0]
    attempt = int(rec.get("attributes", {}).get("ApproximateReceiveCount", 1))
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    out = handle_message(rec["body"], S3Storage(), HandlerConfig.from_env(), attempt=attempt,
                         remaining_ms=remaining)
    return {"status": out.status, "errorCode": out.error_code}
