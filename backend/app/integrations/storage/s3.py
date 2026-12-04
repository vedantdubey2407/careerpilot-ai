from __future__ import annotations

import asyncio
from typing import Any

from app.integrations.storage.base import StorageError


class S3Storage:
    """S3-compatible storage (AWS S3, Cloudflare R2, MinIO, Supabase Storage S3 API).

    Objects are written with server-side encryption where the provider supports it. The bucket
    must be private; files are only ever served through the authenticated API.
    """

    def __init__(
        self,
        bucket: str,
        endpoint: str | None,
        region: str | None,
        access_key: str | None,
        secret_key: str | None,
    ):
        import boto3  # imported lazily so local-only installs don't need it

        self.bucket = bucket
        self._client: Any = boto3.client(
            "s3",
            endpoint_url=endpoint or None,
            region_name=region or None,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
        )

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        try:
            await asyncio.to_thread(
                self._client.put_object, Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
            )
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Upload failed: {type(exc).__name__}") from exc

    async def get(self, key: str) -> bytes:
        try:
            obj = await asyncio.to_thread(self._client.get_object, Bucket=self.bucket, Key=key)
            return await asyncio.to_thread(obj["Body"].read)
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Download failed: {type(exc).__name__}") from exc

    async def delete(self, key: str) -> None:
        try:
            await asyncio.to_thread(self._client.delete_object, Bucket=self.bucket, Key=key)
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Delete failed: {type(exc).__name__}") from exc

    async def exists(self, key: str) -> bool:
        try:
            await asyncio.to_thread(self._client.head_object, Bucket=self.bucket, Key=key)
            return True
        except Exception:  # noqa: BLE001
            return False
