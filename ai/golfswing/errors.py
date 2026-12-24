"""Handled pipeline failures mapped to analysis-error.schema.json error codes."""

from __future__ import annotations

from typing import Any

# Default (Korean, user-facing) message and retryable flag per error code.
ERROR_DEFAULTS: dict[str, tuple[str, bool]] = {
    "INVALID_REQUEST": ("분석 요청 형식이 올바르지 않습니다.", False),
    "VIDEO_NOT_FOUND": ("업로드된 영상을 찾을 수 없습니다. 다시 업로드해 주세요.", False),
    "VIDEO_DECODE_FAILED": ("영상을 읽을 수 없습니다. 파일이 손상되었거나 지원하지 않는 코덱입니다.", False),
    "VIDEO_UNSUPPORTED": ("지원하지 않는 영상입니다. 24fps 이상, 200MB 이하의 mp4/mov 영상을 올려 주세요.", False),
    "VIDEO_TOO_SHORT": ("영상이 너무 짧습니다. 스윙 앞뒤로 1~2초 여유를 두고 촬영해 주세요.", False),
    "VIDEO_TOO_LONG": ("영상이 너무 깁니다. 15초 이하로 스윙 1회만 촬영해 주세요.", False),
    "POSE_NOT_DETECTED": ("영상에서 사람을 충분히 찾지 못했습니다. 전신이 화면에 나오도록 촬영해 주세요.", False),
    "LOW_POSE_QUALITY": ("어깨·골반·손목이 자주 가려져 분석할 수 없습니다. 전신이 잘 보이도록 다시 촬영해 주세요.", False),
    "SWING_NOT_DETECTED": ("스윙 동작을 찾지 못했습니다. 스윙 1회가 처음부터 끝까지 나오도록 촬영해 주세요.", False),
    "REFERENCE_NOT_FOUND": ("비교할 프로 기준 스윙을 찾을 수 없습니다.", False),
    "REFERENCE_INVALID": ("프로 기준 스윙 데이터 형식이 올바르지 않습니다.", False),
    "CAMERA_VIEW_MISMATCH": ("영상의 촬영 각도가 선택한 프로 스윙과 다릅니다.", False),
    "PROCESSING_TIMEOUT": ("분석 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.", True),
    "INTERNAL_ERROR": ("분석 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.", True),
}


class AnalysisError(Exception):
    """A handled failure that ends the analysis with error.json."""

    def __init__(
        self,
        code: str,
        message: str | None = None,
        *,
        retryable: bool | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        if code not in ERROR_DEFAULTS:
            raise ValueError(f"unknown error code: {code}")
        default_msg, default_retry = ERROR_DEFAULTS[code]
        self.code = code
        self.message = (message or default_msg)[:500]
        self.retryable = default_retry if retryable is None else retryable
        # detail values must be scalars (analysis-error.schema.json).
        self.detail = {k: v for k, v in (detail or {}).items()
                       if v is None or isinstance(v, (str, int, float, bool))}
        super().__init__(f"{code}: {self.message}")
