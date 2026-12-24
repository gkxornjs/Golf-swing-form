"""JSON Schema validation against the contract files.

Contract schemas are read from ``contracts/`` at the repo root (or the directory
in ``GOLFSWING_CONTRACTS_DIR``). The pose.json schema is the AI-internal copy in
``golfswing/schema_files/`` because the contract for it is markdown only.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

_PKG_DIR = Path(__file__).resolve().parent


def contracts_dir() -> Path:
    env = os.environ.get("GOLFSWING_CONTRACTS_DIR")
    if env:
        return Path(env)
    for parent in _PKG_DIR.parents:
        cand = parent / "contracts" / "messages"
        if cand.is_dir():
            return parent / "contracts"
    raise FileNotFoundError("contracts/ directory not found; set GOLFSWING_CONTRACTS_DIR")


@lru_cache(maxsize=None)
def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def result_schema() -> dict:
    return _load(str(contracts_dir() / "messages" / "analysis-result.schema.json"))


def error_schema() -> dict:
    return _load(str(contracts_dir() / "messages" / "analysis-error.schema.json"))


def request_schema() -> dict:
    return _load(str(contracts_dir() / "messages" / "analysis-request.schema.json"))


def pose_schema() -> dict:
    return _load(str(_PKG_DIR / "schema_files" / "pose-sequence.schema.json"))


def _validator(schema: dict, ref: str | None = None) -> Draft202012Validator:
    if ref is None:
        return Draft202012Validator(schema, format_checker=FormatChecker())
    registry = Registry().with_resource(schema["$id"], Resource.from_contents(schema))
    return Draft202012Validator({"$ref": schema["$id"] + ref}, registry=registry,
                                format_checker=FormatChecker())


def errors(doc: Any, kind: str) -> list[str]:
    """Validation messages for kind in {result, detail, error, pose, request}."""
    if kind == "result":
        v = _validator(result_schema())
    elif kind == "detail":
        v = _validator(result_schema(), "#/$defs/analysisDetail")
    elif kind == "error":
        v = _validator(error_schema())
    elif kind == "pose":
        v = _validator(pose_schema())
    elif kind == "request":
        v = _validator(request_schema())
    else:
        raise ValueError(kind)
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
            for e in sorted(v.iter_errors(doc), key=lambda e: list(map(str, e.absolute_path)))]


def validate(doc: Any, kind: str) -> None:
    errs = errors(doc, kind)
    if errs:
        raise ValueError(f"{kind} schema violations ({len(errs)}):\n" + "\n".join(errs[:20]))
