"""Analysis request message (contracts/messages/analysis-request.schema.json 0.3.x) parsing.

pipeline.md 1.1:
  * output location unreadable / untrusted -> OutputLocationError (write nothing, let
    SQS retry and dead-letter the message)
  * every other problem -> AnalysisError("INVALID_REQUEST") -> error.json
  * handedness missing -> RIGHT + HANDEDNESS_ASSUMED (not INVALID_REQUEST)
  * unknown fields (incl. 0.2.x ``reference``/``referenceSwingId``) are ignored
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from typing import Any

from golfswing import SUPPORTED_REQUEST_VERSION
from golfswing import schemas
from golfswing.errors import AnalysisError

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
BASELINE_KEY_RE = re.compile(r"^results/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/pose\.json$")


class OutputLocationError(Exception):
    """Cannot trust where results would be written: nothing is written (pipeline.md 1.1 row 1)."""


@dataclass(frozen=True)
class S3Ref:
    bucket: str
    key: str


@dataclass(frozen=True)
class AnalysisRequest:
    analysis_id: str
    video_id: str
    video: S3Ref
    camera_view: str
    club_type: str
    handedness: str | None          # None = not given -> RIGHT assumed
    output_bucket: str
    output_prefix: str
    baseline: S3Ref | None = None
    baseline_analysis_id: str | None = None
    schema_version: str = ""


def parse_output(body: Any, media_bucket: str | None) -> tuple[str, str, str]:
    """(analysisId, output.bucket, output.prefix) or OutputLocationError."""
    if isinstance(body, (bytes, str)):
        try:
            body = json.loads(body)
        except ValueError as e:
            raise OutputLocationError("body is not JSON") from e
    if not isinstance(body, dict):
        raise OutputLocationError("body is not an object")
    aid = body.get("analysisId")
    out = body.get("output")
    if not isinstance(aid, str) or not UUID_RE.match(aid) or not isinstance(out, dict):
        raise OutputLocationError("analysisId/output unreadable")
    bucket, prefix = out.get("bucket"), out.get("prefix")
    if not isinstance(bucket, str) or not isinstance(prefix, str):
        raise OutputLocationError("output.bucket/prefix unreadable")
    if media_bucket is not None and bucket != media_bucket:
        raise OutputLocationError("output.bucket != S3_MEDIA_BUCKET")
    if prefix != f"results/{aid}/":
        raise OutputLocationError("output.prefix != results/{analysisId}/")
    return aid, bucket, prefix


def parse_request(body: Any, media_bucket: str | None) -> tuple[AnalysisRequest, bool]:
    """Validate a message body. Returns (request, handedness_assumed).

    Raises OutputLocationError (write nothing) or AnalysisError INVALID_REQUEST.
    """
    if isinstance(body, (bytes, str)):
        try:
            body = json.loads(body)
        except ValueError as e:
            raise OutputLocationError("body is not JSON") from e
    aid, out_bucket, prefix = parse_output(body, media_bucket)

    def invalid(reason: str) -> AnalysisError:
        return AnalysisError("INVALID_REQUEST", detail={"reason": reason[:300]})

    ver = str(body.get("schemaVersion", ""))
    if ".".join(ver.split(".")[:2]) != SUPPORTED_REQUEST_VERSION:
        raise AnalysisError("INVALID_REQUEST", detail={"reason": "unsupported schemaVersion",
                                                       "schemaVersion": ver[:40],
                                                       "supported": SUPPORTED_REQUEST_VERSION + ".x"})
    doc = copy.deepcopy(body)
    hand_assumed = not (isinstance(doc.get("handedness"), dict) and "user" in doc["handedness"])
    if hand_assumed and doc.get("handedness") in (None, {}):
        doc["handedness"] = {"user": "RIGHT"}  # tolerated omission (pipeline.md 0)
    errs = schemas.errors(doc, "request")
    if errs:
        raise invalid(errs[0])
    if media_bucket is not None and doc["video"]["bucket"] != media_bucket:
        raise invalid("video.bucket != S3_MEDIA_BUCKET")
    if not doc["video"]["key"].startswith("uploads/"):
        raise invalid("video.key must start with uploads/")
    baseline = None
    base_id = None
    if doc.get("baseline") is not None:
        b = doc["baseline"]
        if media_bucket is not None and b["bucket"] != media_bucket:
            raise invalid("baseline.bucket != S3_MEDIA_BUCKET")
        m = BASELINE_KEY_RE.match(b["key"])
        if not m:
            raise invalid("baseline.key must be results/{uuid}/pose.json")
        if m.group(1) != b["analysisId"]:
            raise invalid("baseline.key uuid != baseline.analysisId")
        if b["analysisId"] == aid:
            raise invalid("baseline.analysisId == analysisId")
        baseline = S3Ref(b["bucket"], b["key"])
        base_id = b["analysisId"]
    req = AnalysisRequest(
        analysis_id=aid, video_id=doc["videoId"], video=S3Ref(doc["video"]["bucket"], doc["video"]["key"]),
        camera_view=doc["cameraView"], club_type=doc["clubType"],
        handedness=None if hand_assumed else doc["handedness"]["user"],
        output_bucket=out_bucket, output_prefix=prefix, baseline=baseline, baseline_analysis_id=base_id,
        schema_version=ver)
    return req, hand_assumed
