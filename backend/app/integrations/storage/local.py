from __future__ import annotations

import asyncio
import os
from pathlib import Path

from app.integrations.storage.base import StorageError


class LocalStorage:
    """Filesystem storage for development. Keys are resolved inside the root; traversal is rejected."""

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root):
            raise StorageError("Invalid storage key")
        return p

    async def put(self, key: str, data: bytes, content_type: str) -> None:  # noqa: ARG002
        p = self._path(key)

        def _write() -> None:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(p.suffix + ".tmp")
            tmp.write_bytes(data)
            os.chmod(tmp, 0o600)
            tmp.replace(p)

        await asyncio.to_thread(_write)

    async def get(self, key: str) -> bytes:
        p = self._path(key)
        try:
            return await asyncio.to_thread(p.read_bytes)
        except FileNotFoundError as exc:
            raise StorageError("Object not found") from exc

    async def delete(self, key: str) -> None:
        p = self._path(key)
        await asyncio.to_thread(lambda: p.unlink(missing_ok=True))

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).exists)
