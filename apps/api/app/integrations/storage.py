"""File storage behind one interface: voice notes, lot photos, delivery proofs.

Objects are private. Clients only ever get short-lived signed URLs.
  s3      any S3-compatible bucket (AWS S3, Cloudflare R2, MinIO); presigned GET URLs
  local   development: files on disk, served by /api/v1/files/{key} with an HMAC-signed expiry
  mongo   GridFS in the app's own database (free-tier hosting with no bucket); same signed URLs as local
  memory  tests
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import time
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

ALLOWED_TYPES = {
    "audio/m4a": "m4a", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac", "audio/mpeg": "mp3",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/webm": "webm", "audio/ogg": "ogg",
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
}


class Storage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...
    async def get(self, key: str) -> bytes: ...
    def signed_url(self, key: str, seconds: int | None = None) -> str: ...


def _sig(secret: str, key: str, exp: int) -> str:
    return hmac.new(secret.encode(), f"{key}:{exp}".encode(), hashlib.sha256).hexdigest()


def verify_local_signature(key: str, exp: int, sig: str) -> bool:
    from ..config import get_settings
    if exp < time.time():
        return False
    return hmac.compare_digest(_sig(get_settings().jwt_secret, key, exp), sig)


class _SignedLocalUrls:
    def signed_url(self, key: str, seconds: int | None = None) -> str:
        from ..config import get_settings
        s = get_settings()
        exp = int(time.time()) + (seconds or s.signed_url_seconds)
        return f"{s.public_api_url.rstrip('/')}/api/v1/files/{quote(key)}?exp={exp}&sig={_sig(s.jwt_secret, key, exp)}"


class MemoryStorage(_SignedLocalUrls):
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = (data, content_type)

    async def get(self, key: str) -> bytes:
        if key not in self.objects:
            raise FileNotFoundError(key)
        return self.objects[key][0]

    def content_type(self, key: str) -> str | None:
        return self.objects.get(key, (b"", None))[1]


class LocalStorage(_SignedLocalUrls):
    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("bad key")
        return p

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        await asyncio.to_thread(lambda: (p.parent.mkdir(parents=True, exist_ok=True), p.write_bytes(data)))

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    def content_type(self, key: str) -> str | None:
        ext = key.rsplit(".", 1)[-1]
        return next((t for t, e in ALLOWED_TYPES.items() if e == ext), "application/octet-stream")


class MongoStorage(_SignedLocalUrls):
    """GridFS bucket `files` keyed by object key. Re-uploading a key keeps only the newest copy."""

    def _bucket(self):
        from gridfs import AsyncGridFSBucket

        from ..models import AuditLog  # any initialised document: its database is the app's database
        return AsyncGridFSBucket(AuditLog.get_pymongo_collection().database, bucket_name="files")

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await self._bucket().upload_from_stream(key, data, metadata={"contentType": content_type})

    async def get(self, key: str) -> bytes:
        from gridfs.errors import NoFile
        try:
            stream = await self._bucket().open_download_stream_by_name(key)
        except NoFile:
            raise FileNotFoundError(key) from None
        return await stream.read()

    def content_type(self, key: str) -> str | None:
        ext = key.rsplit(".", 1)[-1]
        return next((t for t, e in ALLOWED_TYPES.items() if e == ext), "application/octet-stream")


class S3Storage:
    def __init__(self, bucket: str, endpoint_url: str | None, region: str, access_key: str | None,
                 secret_key: str | None, default_seconds: int) -> None:
        import boto3
        from botocore.config import Config
        self.bucket, self.default_seconds = bucket, default_seconds
        self.s3 = boto3.client("s3", endpoint_url=endpoint_url, region_name=region, aws_access_key_id=access_key,
                               aws_secret_access_key=secret_key, config=Config(signature_version="s3v4"))

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(self.s3.put_object, Bucket=self.bucket, Key=key, Body=data, ContentType=content_type,
                                ServerSideEncryption="AES256")

    async def get(self, key: str) -> bytes:
        obj = await asyncio.to_thread(self.s3.get_object, Bucket=self.bucket, Key=key)
        return await asyncio.to_thread(obj["Body"].read)

    def signed_url(self, key: str, seconds: int | None = None) -> str:
        return self.s3.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": key},
                                              ExpiresIn=seconds or self.default_seconds)


_storage: Storage | None = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        from ..config import get_settings
        s = get_settings()
        if s.storage_backend == "s3":
            if not s.s3_bucket:
                raise RuntimeError("S3_BUCKET is not set")
            _storage = S3Storage(s.s3_bucket, s.s3_endpoint_url, s.s3_region, s.s3_access_key_id,
                                 s.s3_secret_access_key, s.signed_url_seconds)
        elif s.storage_backend == "memory":
            _storage = MemoryStorage()
        elif s.storage_backend == "mongo":
            _storage = MongoStorage()
        else:
            _storage = LocalStorage(s.local_storage_dir)
    return _storage


def set_storage(st: Storage) -> None:
    global _storage
    _storage = st


def sign_key(key: str | None) -> str | None:
    """Stored values are object keys; anything already a URL (legacy) is passed through."""
    if not key:
        return None
    if key.startswith(("http://", "https://")):
        return key
    return get_storage().signed_url(key)
