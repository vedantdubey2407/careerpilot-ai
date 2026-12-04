from __future__ import annotations

from typing import Protocol


class StorageError(Exception):
    pass


class ObjectStorage(Protocol):
    """Minimal object-storage interface. Keys are generated server-side, never from user filenames."""

    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...

    async def exists(self, key: str) -> bool: ...
