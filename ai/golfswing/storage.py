"""Object storage used by the message handler, and output sinks.

``LocalStorage`` maps ``s3://{bucket}/{key}`` to ``{root}/{bucket}/{key}`` so the
Lambda flow (handler.handle_message) runs locally and in tests without AWS.
``S3Storage`` wraps a boto3 S3 client (imported lazily; boto3 is part of the
Lambda Python runtime image, not of requirements.txt).
"""

from __future__ import annotations

import os
import shutil
from typing import Any, Protocol


class ObjectNotFound(Exception):
    """404 (or 403 without ListBucket, which S3 returns for a missing key)."""


class Storage(Protocol):
    def head(self, bucket: str, key: str) -> int | None: ...          # size or None if missing
    def download(self, bucket: str, key: str, dest: str) -> None: ...
    def get_bytes(self, bucket: str, key: str) -> bytes: ...          # raises ObjectNotFound
    def put_bytes(self, bucket: str, key: str, data: bytes, content_type: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str) -> None:
        self.root = root

    def path(self, bucket: str, key: str) -> str:
        if key.startswith("/") or ".." in key.split("/"):
            raise ValueError(f"unsafe key {key!r}")
        return os.path.join(self.root, bucket, *key.split("/"))

    def head(self, bucket: str, key: str) -> int | None:
        p = self.path(bucket, key)
        return os.path.getsize(p) if os.path.isfile(p) else None

    def download(self, bucket: str, key: str, dest: str) -> None:
        p = self.path(bucket, key)
        if not os.path.isfile(p):
            raise ObjectNotFound(key)
        shutil.copyfile(p, dest)

    def get_bytes(self, bucket: str, key: str) -> bytes:
        p = self.path(bucket, key)
        if not os.path.isfile(p):
            raise ObjectNotFound(key)
        with open(p, "rb") as f:
            return f.read()

    def put_bytes(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        p = self.path(bucket, key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)


class S3Storage:
    """boto3 adapter. Not-found/forbidden map to None / ObjectNotFound; other errors propagate
    (transient -> SQS retry, pipeline.md 9)."""

    def __init__(self, client: Any = None) -> None:
        if client is None:  # pragma: no cover - needs AWS
            import boto3

            client = boto3.client("s3")
        self.client = client

    @staticmethod
    def _missing(e: Exception) -> bool:
        resp = getattr(e, "response", None) or {}
        code = str(resp.get("Error", {}).get("Code", ""))
        status = resp.get("ResponseMetadata", {}).get("HTTPStatusCode")
        return code in ("404", "403", "NoSuchKey", "NotFound", "AccessDenied") or status in (403, 404)

    def head(self, bucket: str, key: str) -> int | None:
        try:
            return int(self.client.head_object(Bucket=bucket, Key=key)["ContentLength"])
        except Exception as e:  # noqa: BLE001 - botocore ClientError without importing botocore
            if self._missing(e):
                return None
            raise

    def download(self, bucket: str, key: str, dest: str) -> None:
        try:
            self.client.download_file(bucket, key, dest)
        except Exception as e:  # noqa: BLE001
            if self._missing(e):
                raise ObjectNotFound(key) from e
            raise

    def get_bytes(self, bucket: str, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=bucket, Key=key)["Body"].read()
        except Exception as e:  # noqa: BLE001
            if self._missing(e):
                raise ObjectNotFound(key) from e
            raise

    def put_bytes(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)


# --------------------------------------------------------------------------- sinks

class Sink(Protocol):
    def write(self, name: str, data: bytes) -> str: ...   # returns a location string


class DirSink:
    """Local result folder playing the role of ``output.prefix``."""

    def __init__(self, out_dir: str) -> None:
        self.out_dir = out_dir

    def write(self, name: str, data: bytes) -> str:
        os.makedirs(self.out_dir, exist_ok=True)
        p = os.path.join(self.out_dir, name)
        tmp = p + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
        return p


class StorageSink:
    def __init__(self, storage: Storage, bucket: str, prefix: str) -> None:
        self.storage, self.bucket, self.prefix = storage, bucket, prefix

    def write(self, name: str, data: bytes) -> str:
        key = self.prefix + name
        self.storage.put_bytes(self.bucket, key, data, "application/json")
        return key
