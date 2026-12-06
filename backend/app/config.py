"""Application configuration loaded from environment variables.

Every provider, model identifier and secret is configurable here. Nothing in the
codebase should hardcode an LLM model name or an API key.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    APP_NAME: str = "CareerPilot AI"
    ENVIRONMENT: Literal["development", "test", "staging", "production"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    FRONTEND_URL: str = "http://localhost:3000"
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])
    LOG_LEVEL: str = "INFO"

    # --- Security ---
    SECRET_KEY: SecretStr = SecretStr("change-me-in-env")
    JWT_SECRET_KEY: SecretStr = SecretStr("change-me-in-env")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    AUTH_RATE_LIMIT_PER_MINUTE: int = 10
    API_RATE_LIMIT_PER_MINUTE: int = 120
    AI_RATE_LIMIT_PER_MINUTE: int = 20  # endpoints that call the LLM
    MAX_OPTIMIZE_REWRITES: int = 8  # bullets rewritten per role-specific version (bounds cost)

    # --- Database / cache ---
    DATABASE_URL: str = "postgresql+asyncpg://careerpilot:careerpilot@localhost:5432/careerpilot"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 10
    REDIS_URL: str = "redis://localhost:6379/0"

    # --- LLM (provider-agnostic) ---
    LLM_PROVIDER: Literal["openrouter", "openai_compatible", "none"] = "none"
    LLM_API_KEY: SecretStr | None = None
    LLM_BASE_URL: str | None = None
    LLM_MODEL: str | None = None
    LLM_FALLBACK_MODEL: str | None = None
    LLM_TIMEOUT_SECONDS: float = 60.0
    LLM_MAX_RETRIES: int = 2
    # Optional: your provider's price per million tokens, used only to estimate cost in the usage report.
    # Leave unset when unknown (the report then says cost isn't configured); 0 for free models.
    LLM_COST_INPUT_PER_MTOK: float | None = None
    LLM_COST_OUTPUT_PER_MTOK: float | None = None
    LLM_JSON_MODE: bool = True  # send response_format=json_object (disable for providers that reject it)
    OPENROUTER_API_KEY: SecretStr | None = None

    # --- Embeddings ---
    # fastembed: ONNX build of the model, no PyTorch (recommended). sentence_transformers: PyTorch.
    # openai_compatible: hosted embeddings API. hashing: lexical fallback for tests/offline (not semantic).
    EMBEDDING_PROVIDER: Literal["fastembed", "sentence_transformers", "openai_compatible", "hashing", "none"] = (
        "fastembed"
    )
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_CACHE_DIR: str | None = None  # where fastembed keeps downloaded models (a volume in Docker)
    EMBEDDING_DIM: int = 384
    EMBEDDING_API_KEY: SecretStr | None = None
    EMBEDDING_BASE_URL: str | None = None

    # --- Job providers ---
    ADZUNA_APP_ID: str | None = None
    ADZUNA_APP_KEY: SecretStr | None = None
    ADZUNA_COUNTRY: str = "in"
    REMOTIVE_ENABLED: bool = False
    ARBEITNOW_ENABLED: bool = False
    GREENHOUSE_BOARDS: Annotated[list[str], NoDecode] = Field(default_factory=list)
    LEVER_COMPANIES: Annotated[list[str], NoDecode] = Field(default_factory=list)
    JOB_PROVIDER_TIMEOUT_SECONDS: float = 20.0
    DEMO_JOBS_ENABLED: bool = False
    # Remotive asks for at most ~4 fetches/day and blocks >2 requests/minute.
    REMOTIVE_CATEGORIES: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["software-dev", "data"])
    REMOTIVE_MIN_INTERVAL_HOURS: float = 6.0
    ARBEITNOW_MAX_PAGES: int = 3
    # Adzuna queries as "what|where" pairs, e.g. "python developer|bangalore".
    ADZUNA_QUERIES: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["software developer|bangalore", "python developer|india", "machine learning|india"]
    )
    ADZUNA_MAX_PAGES: int = 2
    PROVIDER_MIN_INTERVAL_MINUTES: float = 60.0  # per provider+scope, all providers
    INGEST_SCHEDULE_HOURS: int = 6  # worker cron
    JOB_STALE_DAYS: int = 45  # search-based sources: unseen this long => expired
    ADMIN_EMAILS: Annotated[list[str], NoDecode] = Field(default_factory=list)  # may trigger ingestion via the API

    # --- Search ---
    SEARCH_SEMANTIC_WEIGHT: float = 0.6
    SEARCH_KEYWORD_WEIGHT: float = 0.4
    SEARCH_RRF_K: int = 60
    SEARCH_CANDIDATES: int = 200  # per retrieval leg before fusion
    # Semantic-only hits below this cosine similarity are dropped (tune per model; see docs/EVALUATION.md).
    SEARCH_MIN_SIMILARITY: float = 0.25
    SEARCH_MIN_SIMILARITY_LEXICAL: float = 0.12  # for the hashing fallback embedder

    # --- Storage ---
    STORAGE_PROVIDER: Literal["local", "s3"] = "local"
    LOCAL_STORAGE_PATH: str = "./storage"
    OBJECT_STORAGE_BUCKET: str | None = None
    OBJECT_STORAGE_ENDPOINT: str | None = None
    OBJECT_STORAGE_REGION: str | None = None
    OBJECT_STORAGE_ACCESS_KEY: SecretStr | None = None
    OBJECT_STORAGE_SECRET_KEY: SecretStr | None = None
    MAX_UPLOAD_MB: int = 5
    MAX_RESUME_PAGES: int = 10
    OCR_ENABLED: bool = True  # used only if the `tesseract` binary is installed

    # --- Background work ---
    TASK_MODE: Literal["inline", "queue"] = "inline"  # queue = arq worker over Redis

    # --- Recommendation weights (tunable) ---
    WEIGHT_SKILLS: float = 0.30
    WEIGHT_EXPERIENCE: float = 0.25
    WEIGHT_SEMANTIC: float = 0.20
    WEIGHT_LOCATION: float = 0.15
    WEIGHT_PREFERENCE: float = 0.10
    # Cosine similarity is mapped linearly onto 0–100 between these bounds (per embedder type).
    MATCH_SEMANTIC_FLOOR: float = 0.10
    MATCH_SEMANTIC_CEIL: float = 0.60
    MATCH_SEMANTIC_FLOOR_LEXICAL: float = 0.05
    MATCH_SEMANTIC_CEIL_LEXICAL: float = 0.45
    MATCH_POOL_SIZE: int = 300  # candidate postings scored per generation
    MATCH_STORE_LIMIT: int = 50  # recommendations kept per user
    MATCH_MAX_PER_COMPANY: int = 3  # diversity cap
    # Eligibility caps on the final score (see docs/AI_ARCHITECTURE.md, "Recommendations").
    MATCH_CAP_ABROAD: float = 45.0  # job in another country you didn't list
    MATCH_CAP_LEVEL_GAP: float = 55.0  # role two or more levels above yours

    @field_validator("LLM_COST_INPUT_PER_MTOK", "LLM_COST_OUTPUT_PER_MTOK", mode="before")
    @classmethod
    def _blank_is_none(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator(
        "CORS_ORIGINS",
        "GREENHOUSE_BOARDS",
        "LEVER_COMPANIES",
        "REMOTIVE_CATEGORIES",
        "ADZUNA_QUERIES",
        "ADMIN_EMAILS",
        mode="before",
    )
    @classmethod
    def _split_csv(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                import json

                return json.loads(v)
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    @model_validator(mode="after")
    def _check_weights(self) -> Settings:
        ws = [
            self.WEIGHT_SKILLS,
            self.WEIGHT_EXPERIENCE,
            self.WEIGHT_SEMANTIC,
            self.WEIGHT_LOCATION,
            self.WEIGHT_PREFERENCE,
        ]
        if any(w < 0 for w in ws) or abs(sum(ws) - 1.0) > 1e-6:
            raise ValueError(f"WEIGHT_* must be non-negative and sum to 1.0 (got {sum(ws):.4f})")
        if not self.MATCH_SEMANTIC_FLOOR < self.MATCH_SEMANTIC_CEIL:
            raise ValueError("MATCH_SEMANTIC_FLOOR must be below MATCH_SEMANTIC_CEIL")
        if not self.MATCH_SEMANTIC_FLOOR_LEXICAL < self.MATCH_SEMANTIC_CEIL_LEXICAL:
            raise ValueError("MATCH_SEMANTIC_FLOOR_LEXICAL must be below MATCH_SEMANTIC_CEIL_LEXICAL")
        return self

    def match_caps(self):
        from app.services.matching.scorer import Caps

        return Caps(abroad=self.MATCH_CAP_ABROAD, level_gap=self.MATCH_CAP_LEVEL_GAP)

    def match_weights(self):
        from app.services.matching.scorer import Weights

        return Weights(
            skills=self.WEIGHT_SKILLS,
            experience=self.WEIGHT_EXPERIENCE,
            semantic=self.WEIGHT_SEMANTIC,
            location=self.WEIGHT_LOCATION,
            preference=self.WEIGHT_PREFERENCE,
        )

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def llm_api_key(self) -> str | None:
        key = self.LLM_API_KEY or self.OPENROUTER_API_KEY
        return key.get_secret_value() if key else None

    @property
    def llm_base_url(self) -> str:
        if self.LLM_BASE_URL:
            return self.LLM_BASE_URL.rstrip("/")
        return "https://openrouter.ai/api/v1"

    @property
    def llm_configured(self) -> bool:
        key = self.LLM_API_KEY or self.OPENROUTER_API_KEY
        return self.LLM_PROVIDER != "none" and key is not None and bool(self.LLM_MODEL)

    def assert_production_safe(self) -> None:
        """Refuse to boot in production with default secrets."""
        if not self.is_production:
            return
        for name in ("SECRET_KEY", "JWT_SECRET_KEY"):
            value = getattr(self, name).get_secret_value()
            if value in ("", "change-me-in-env") or len(value) < 32:
                raise RuntimeError(f"{name} must be set to a strong value (32+ characters) in production")
        if "*" in self.CORS_ORIGINS:
            raise RuntimeError("CORS_ORIGINS can't be '*' in production; list your frontend's origin")
        if self.DEMO_JOBS_ENABLED:
            raise RuntimeError("DEMO_JOBS_ENABLED must be false in production (sample postings aren't real jobs)")

    def production_warnings(self) -> list[str]:
        """Settings that work but are probably wrong for a real deployment (logged at startup)."""
        if not self.is_production:
            return []
        out = []
        if not self.FRONTEND_URL.startswith("https://"):
            out.append("FRONTEND_URL isn't https: refresh cookies are sent only over HTTPS in production")
        if any(o.startswith("http://localhost") for o in self.CORS_ORIGINS):
            out.append("CORS_ORIGINS still allows localhost")
        if self.STORAGE_PROVIDER == "local":
            out.append("STORAGE_PROVIDER=local: resume files live on this machine's disk; back up the volume")
        if not self.llm_configured:
            out.append("No AI provider configured: the assistant, interviews scoring and documents are off")
        return out


@lru_cache
def get_settings() -> Settings:
    return Settings()
