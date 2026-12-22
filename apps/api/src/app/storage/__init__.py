"""Armazenamento de arquivos (XML brutos, uploads e PDFs) — local ou S3/R2 (SPEC §5)."""

import base64
import hashlib
import hmac
import json
import time
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from app.config import get_settings


class StorageError(Exception):
    pass


class StorageBackend(Protocol):
    def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None: ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def signed_url(self, key: str, ttl_seconds: int, filename: str | None = None) -> str: ...


def _safe_key(key: str) -> str:
    path = PurePosixPath(key)
    if path.is_absolute() or ".." in path.parts or "\\" in key or not key:
        raise StorageError(f"chave de armazenamento inválida: {key!r}")
    return str(path)


def _secret() -> bytes:
    return get_settings().app_secret_key.get_secret_value().encode()


def sign_download(key: str, ttl_seconds: int, filename: str | None) -> str:
    payload = json.dumps(
        {"k": key, "e": int(time.time()) + ttl_seconds, "f": filename}, separators=(",", ":")
    ).encode()
    sig = hmac.new(_secret(), payload, hashlib.sha256).digest()
    return (
        base64.urlsafe_b64encode(payload).decode().rstrip("=")
        + "."
        + base64.urlsafe_b64encode(sig).decode().rstrip("=")
    )


def verify_download(token: str) -> tuple[str, str | None]:
    try:
        raw_payload, raw_sig = token.split(".")
        payload = base64.urlsafe_b64decode(raw_payload + "=" * (-len(raw_payload) % 4))
        sig = base64.urlsafe_b64decode(raw_sig + "=" * (-len(raw_sig) % 4))
    except ValueError as exc:
        raise StorageError("link inválido") from exc
    expected = hmac.new(_secret(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        raise StorageError("link inválido")
    data: dict[str, Any] = json.loads(payload)
    if int(data["e"]) < time.time():
        raise StorageError("link expirado")
    return str(data["k"]), data.get("f")


class LocalStorage:
    def __init__(self, base: str | Path) -> None:
        self.base = Path(base).resolve()

    def _path(self, key: str) -> Path:
        path = (self.base / _safe_key(key)).resolve()
        if self.base not in path.parents:
            raise StorageError(f"chave fora da área de armazenamento: {key!r}")
        return path

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise StorageError(f"arquivo não encontrado: {key}")
        return path.read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def signed_url(self, key: str, ttl_seconds: int, filename: str | None = None) -> str:
        return f"/api/v1/files/{sign_download(_safe_key(key), ttl_seconds, filename)}"


class S3Storage:  # pragma: no cover - exercitado apenas com S3/R2 real
    def __init__(self) -> None:
        import boto3

        s = get_settings()
        if not s.s3_bucket:
            raise StorageError("S3_BUCKET não configurado")
        self.bucket = s.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=s.s3_endpoint_url or None,
            aws_access_key_id=s.s3_access_key_id.get_secret_value() if s.s3_access_key_id else None,
            aws_secret_access_key=(
                s.s3_secret_access_key.get_secret_value() if s.s3_secret_access_key else None
            ),
        )

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self.client.put_object(
            Bucket=self.bucket, Key=_safe_key(key), Body=data, ContentType=content_type
        )

    def get(self, key: str) -> bytes:
        obj = self.client.get_object(Bucket=self.bucket, Key=_safe_key(key))
        return bytes(obj["Body"].read())

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=_safe_key(key))
        except Exception:
            return False
        return True

    def signed_url(self, key: str, ttl_seconds: int, filename: str | None = None) -> str:
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": _safe_key(key)}
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return str(
            self.client.generate_presigned_url("get_object", Params=params, ExpiresIn=ttl_seconds)
        )


@lru_cache
def get_storage() -> StorageBackend:
    settings = get_settings()
    if settings.storage_backend == "s3":
        return S3Storage()
    return LocalStorage(settings.storage_local_path)
