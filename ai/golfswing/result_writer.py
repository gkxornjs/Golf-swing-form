"""Write analysis outputs in contract order (pipeline.md section 9).

The local output directory plays the role of the S3 ``output.prefix``:
  success: [pose.json] -> detail.json -> result.json (always last)
  handled failure: error.json only
Keys recorded inside the documents (``detailRef.key``) use the logical S3 prefix
``results/{analysisId}/`` so the files are byte-identical to what the Lambda
would upload.
"""

from __future__ import annotations

import json
import os
from typing import Any

from golfswing import PIPELINE_VERSION, RESULT_SCHEMA_VERSION
from golfswing import schemas
from golfswing.errors import AnalysisError
from golfswing.sequence import utc_now

OUTPUT_FILES = ("pose.json", "detail.json", "result.json", "error.json")


def default_prefix(analysis_id: str) -> str:
    return f"results/{analysis_id}/"


def _dump(doc: Any) -> bytes:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _atomic_write(path: str, data: bytes) -> None:
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def clear_outputs(out_dir: str) -> None:
    """Local only: remove outputs of a previous run so result/error never coexist.
    (The Lambda cannot do this; see pipeline.md 9 '멱등'.)"""
    for name in OUTPUT_FILES:
        p = os.path.join(out_dir, name)
        if os.path.exists(p):
            os.remove(p)


def write_success(out_dir: str, prefix: str, result: dict, detail: dict,
                  user_pose: dict | None = None, validate: bool = True) -> list[str]:
    """Write [pose.json] -> detail.json -> result.json. Returns written paths in order."""
    os.makedirs(out_dir, exist_ok=True)
    detail_bytes = _dump(detail)
    result = dict(result)
    result["detailRef"] = {"key": f"{prefix}detail.json", "sizeBytes": len(detail_bytes),
                           "contentType": "application/json"}
    if validate:
        schemas.validate(detail, "detail")
        schemas.validate(result, "result")
        if user_pose is not None:
            schemas.validate(user_pose, "pose")
    written = []
    if user_pose is not None:
        p = os.path.join(out_dir, "pose.json")
        _atomic_write(p, _dump(user_pose))
        written.append(p)
    p = os.path.join(out_dir, "detail.json")
    _atomic_write(p, detail_bytes)
    written.append(p)
    p = os.path.join(out_dir, "result.json")
    _atomic_write(p, _dump(result))
    written.append(p)
    return written


def error_doc(analysis_id: str, err: AnalysisError, *, video_id: str | None = None,
              reference_swing_id: str | None = None, processing_ms: int | None = None,
              pipeline: dict | None = None, attempt: int | None = None) -> dict:
    doc: dict[str, Any] = {
        "schemaVersion": RESULT_SCHEMA_VERSION,
        "analysisId": analysis_id,
        "status": "FAILED",
        "errorCode": err.code,
        "message": err.message,
        "retryable": err.retryable,
        "occurredAt": utc_now(),
    }
    if video_id:
        doc["videoId"] = video_id
    if reference_swing_id:
        doc["referenceSwingId"] = reference_swing_id
    if attempt:
        doc["attempt"] = attempt
    if processing_ms is not None:
        doc["processingMs"] = max(0, int(processing_ms))
    doc["pipeline"] = pipeline or {"pipelineVersion": PIPELINE_VERSION}
    if err.detail:
        doc["detail"] = dict(err.detail)
    return doc


def write_error(out_dir: str, doc: dict, validate: bool = True) -> str:
    os.makedirs(out_dir, exist_ok=True)
    if validate:
        schemas.validate(doc, "error")
    p = os.path.join(out_dir, "error.json")
    _atomic_write(p, _dump(doc))
    return p
