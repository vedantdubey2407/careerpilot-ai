from __future__ import annotations

from functools import lru_cache

from app.config import get_settings
from app.integrations.storage.base import ObjectStorage, StorageError
from app.integrations.storage.local import LocalStorage

__all__ = ["ObjectStorage", "StorageError", "get_storage"]


@lru_cache
def get_storage() -> ObjectStorage:
    s = get_settings()
    if s.STORAGE_PROVIDER == "s3":
        if not s.OBJECT_STORAGE_BUCKET:
            raise RuntimeError("STORAGE_PROVIDER=s3 requires OBJECT_STORAGE_BUCKET")
        from app.integrations.storage.s3 import S3Storage

        return S3Storage(
            bucket=s.OBJECT_STORAGE_BUCKET,
            endpoint=s.OBJECT_STORAGE_ENDPOINT,
            region=s.OBJECT_STORAGE_REGION,
            access_key=s.OBJECT_STORAGE_ACCESS_KEY.get_secret_value() if s.OBJECT_STORAGE_ACCESS_KEY else None,
            secret_key=s.OBJECT_STORAGE_SECRET_KEY.get_secret_value() if s.OBJECT_STORAGE_SECRET_KEY else None,
        )
    return LocalStorage(s.LOCAL_STORAGE_PATH)
