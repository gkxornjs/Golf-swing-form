"""Write analysis outputs in contract order (pipeline.md section 9).

  success: pose.json -> detail.json -> result.json (always last)
  handled failure: error.json only
Keys recorded inside result.json (``detailRef.key``, ``poseRef.key``) are
``output.prefix + name`` so local files are byte-identical to what the Lambda
uploads. Every document is validated against the contract schema before anything
is written.
"""

from __future__ import annotations

import json
import os
from typing import Any

from golfswing import ERROR_SCHEMA_VERSION, PIPELINE_VERSION
from golfswing import schemas
from golfswing.errors import AnalysisError
from golfswing.sequence import utc_now
from golfswing.storage import DirSink, Sink

OUTPUT_FILES = ("pose.json", "detail.json", "result.json", "error.json")


def default_prefix(analysis_id: str) -> str:
    return f"results/{analysis_id}/"


def dump(doc: Any) -> bytes:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def clear_outputs(out_dir: str) -> None:
    """Local only: remove outputs of a previous run so result/error never coexist.
    (The Lambda cannot do this; see pipeline.md 9 '멱등'.)"""
    for name in OUTPUT_FILES:
        p = os.path.join(out_dir, name)
        if os.path.exists(p):
            os.remove(p)


def _sink(target: Sink | str) -> Sink:
    return DirSink(target) if isinstance(target, str) else target


def write_success(target: Sink | str, prefix: str, result: dict, detail: dict, pose: dict,
                  validate: bool = True) -> list[str]:
    """Write pose.json -> detail.json -> result.json. Returns written locations in order."""
    sink = _sink(target)
    pose_bytes = dump(pose)
    detail_bytes = dump(detail)
    result = dict(result)
    result["detailRef"] = {"key": f"{prefix}detail.json", "sizeBytes": len(detail_bytes),
                           "contentType": "application/json"}
    result["poseRef"] = {"key": f"{prefix}pose.json", "sizeBytes": len(pose_bytes)}
    if validate:
        schemas.validate(pose, "pose")
        schemas.validate(detail, "detail")
        schemas.validate(result, "result")
    return [sink.write("pose.json", pose_bytes), sink.write("detail.json", detail_bytes),
            sink.write("result.json", dump(result))]


def error_doc(analysis_id: str, err: AnalysisError, *, video_id: str | None = None,
              baseline_analysis_id: str | None = None, processing_ms: int | None = None,
              pipeline: dict | None = None, attempt: int | None = None) -> dict:
    doc: dict[str, Any] = {
        "schemaVersion": ERROR_SCHEMA_VERSION,
        "analysisId": analysis_id,
        "status": "FAILED",
        "errorCode": err.code,
        "message": err.message,
        "retryable": err.retryable,
        "occurredAt": utc_now(),
    }
    if video_id:
        doc["videoId"] = video_id
    if baseline_analysis_id:
        doc["baselineAnalysisId"] = baseline_analysis_id
    if attempt:
        doc["attempt"] = int(attempt)
    if processing_ms is not None:
        doc["processingMs"] = max(0, int(processing_ms))
    doc["pipeline"] = pipeline or {"pipelineVersion": PIPELINE_VERSION}
    if err.detail:
        doc["detail"] = dict(err.detail)
    return doc


def write_error(target: Sink | str, doc: dict, validate: bool = True) -> str:
    if validate:
        schemas.validate(doc, "error")
    return _sink(target).write("error.json", dump(doc))
