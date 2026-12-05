"""Configurable text embeddings.

Providers (EMBEDDING_PROVIDER):
- fastembed (default): ONNX build of EMBEDDING_MODEL (all-MiniLM-L6-v2, 384-d). No PyTorch. The model
  downloads on first use (needs network access to huggingface.co).
- sentence_transformers: the same models via PyTorch (`pip install sentence-transformers`).
- openai_compatible: any /embeddings endpoint (EMBEDDING_BASE_URL, EMBEDDING_API_KEY); asks for
  EMBEDDING_DIM dimensions.
- hashing: a deterministic lexical vector (signed feature hashing of words, word pairs and character
  trigrams). It is NOT semantic: it captures word overlap, not meaning. It exists so the pipeline works
  offline and in CI, and every place it's used is labelled.

Every vector is checked against EMBEDDING_DIM (the pgvector column size). The model id
"<provider>:<model>" is stored with each vector, so changing the model triggers re-embedding instead of
mixing incompatible vectors.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import re
from functools import lru_cache
from typing import Any, Protocol

import httpx

from app.config import get_settings
from app.utils.logging import get_logger

log = get_logger(__name__)


class EmbeddingUnavailableError(Exception):
    """The configured embedding provider can't produce vectors right now (not configured, model download
    blocked, API down). Callers degrade to keyword search and say so."""


class Embedder(Protocol):
    model_id: str
    dim: int
    semantic: bool

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


def _check(vectors: list[list[float]], dim: int, model_id: str) -> list[list[float]]:
    for v in vectors:
        if len(v) != dim:
            raise EmbeddingUnavailableError(
                f"{model_id} returned {len(v)}-dimensional vectors but the database expects {dim}. "
                "Use a model with the configured EMBEDDING_DIM, or add a migration for the new size."
            )
    return vectors


class FastEmbedEmbedder:
    semantic = True

    def __init__(self, model: str, dim: int):
        self.model_name, self.dim = model, dim
        self.model_id = f"fastembed:{model}"
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:
                raise EmbeddingUnavailableError("fastembed is not installed") from exc
            try:
                cache = get_settings().EMBEDDING_CACHE_DIR
                self._model = (
                    TextEmbedding(model_name=self.model_name, cache_dir=cache)
                    if cache
                    else TextEmbedding(model_name=self.model_name)
                )
            except Exception as exc:  # noqa: BLE001 — download/network/unsupported model
                raise EmbeddingUnavailableError(
                    f"Couldn't load embedding model {self.model_name}: {type(exc).__name__}. "
                    "The first run downloads it from huggingface.co."
                ) from exc
        return self._model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        def run() -> list[list[float]]:
            model = self._load()
            return [[float(x) for x in v] for v in model.embed(texts, batch_size=32)]

        return _check(await asyncio.to_thread(run), self.dim, self.model_id)


class SentenceTransformersEmbedder:
    semantic = True

    def __init__(self, model: str, dim: int):
        self.model_name, self.dim = model, dim
        self.model_id = f"sentence_transformers:{model}"
        self._model: Any = None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        def run() -> list[list[float]]:
            if self._model is None:
                try:
                    from sentence_transformers import SentenceTransformer
                except ImportError as exc:
                    raise EmbeddingUnavailableError("sentence-transformers is not installed") from exc
                try:
                    self._model = SentenceTransformer(self.model_name)
                except Exception as exc:  # noqa: BLE001
                    raise EmbeddingUnavailableError(f"Couldn't load {self.model_name}: {type(exc).__name__}") from exc
            vecs = self._model.encode(texts, batch_size=32, normalize_embeddings=True)
            return [[float(x) for x in v] for v in vecs]

        return _check(await asyncio.to_thread(run), self.dim, self.model_id)


class OpenAICompatibleEmbedder:
    semantic = True

    def __init__(self, model: str, dim: int, base_url: str, api_key: str):
        self.model_name, self.dim, self.base_url, self.api_key = model, dim, base_url.rstrip("/"), api_key
        self.model_id = f"openai_compatible:{model}"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        async with httpx.AsyncClient(timeout=60) as client:
            for i in range(0, len(texts), 64):
                try:
                    resp = await client.post(
                        f"{self.base_url}/embeddings",
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json={"model": self.model_name, "input": texts[i : i + 64], "dimensions": self.dim},
                    )
                except httpx.HTTPError as exc:
                    raise EmbeddingUnavailableError(f"Embedding API unreachable: {type(exc).__name__}") from exc
                if resp.status_code != 200:
                    raise EmbeddingUnavailableError(f"Embedding API returned HTTP {resp.status_code}")
                data = sorted(resp.json().get("data", []), key=lambda d: d.get("index", 0))
                out += [d["embedding"] for d in data]
        return _check(out, self.dim, self.model_id)


_TOKEN = re.compile(r"[a-z0-9+#.]+")


class HashingEmbedder:
    """Lexical fallback (not semantic). Deterministic across processes and machines."""

    semantic = False

    def __init__(self, dim: int):
        self.dim = dim
        self.model_id = "hashing:v1"

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        toks = [t.strip(".") for t in _TOKEN.findall(text.lower()) if t.strip(".")]
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
        for t in toks:
            padded = f"^{t}$"
            feats += [padded[i : i + 3] for i in range(len(padded) - 2)]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return _check([self._vec(t) for t in texts], self.dim, self.model_id)


@lru_cache
def get_embedder() -> Embedder:
    s = get_settings()
    p = s.EMBEDDING_PROVIDER
    if p == "fastembed":
        return FastEmbedEmbedder(s.EMBEDDING_MODEL, s.EMBEDDING_DIM)
    if p == "sentence_transformers":
        return SentenceTransformersEmbedder(s.EMBEDDING_MODEL, s.EMBEDDING_DIM)
    if p == "openai_compatible":
        if not (s.EMBEDDING_BASE_URL and s.EMBEDDING_API_KEY):
            raise EmbeddingUnavailableError(
                "openai_compatible embeddings need EMBEDDING_BASE_URL and EMBEDDING_API_KEY"
            )
        return OpenAICompatibleEmbedder(
            s.EMBEDDING_MODEL, s.EMBEDDING_DIM, s.EMBEDDING_BASE_URL, s.EMBEDDING_API_KEY.get_secret_value()
        )
    if p == "hashing":
        return HashingEmbedder(s.EMBEDDING_DIM)
    raise EmbeddingUnavailableError("Embeddings are disabled (EMBEDDING_PROVIDER=none).")


def job_embedding_text(title: str, company: str, location: str | None, skills: list[str], description: str) -> str:
    """What gets embedded for a job: the parts that describe the role, capped to the model's useful length."""
    head = f"{title}. {company}. {location or ''}."
    sk = f" Skills: {', '.join(skills)}." if skills else ""
    return f"{head}{sk} {description[:1500]}"
