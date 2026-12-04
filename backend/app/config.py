"""Application configuration loaded from environment variables.

Every provider, model identifier and secret is configurable here. Nothing in the
codebase should hardcode an LLM model name or an API key.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    APP_NAME: str = "CareerPilot AI"
    ENVIRONMENT: Literal["development", "test", "staging", "production"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    FRONTEND_URL: str = "http://localhost:3000"
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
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
    LLM_JSON_MODE: bool = True  # send response_format=json_object (disable for providers that reject it)
    OPENROUTER_API_KEY: SecretStr | None = None

    # --- Embeddings ---
    EMBEDDING_PROVIDER: Literal["sentence_transformers", "openai_compatible", "none"] = "sentence_transformers"
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_DIM: int = 384
    EMBEDDING_API_KEY: SecretStr | None = None
    EMBEDDING_BASE_URL: str | None = None

    # --- Job providers ---
    ADZUNA_APP_ID: str | None = None
    ADZUNA_APP_KEY: SecretStr | None = None
    ADZUNA_COUNTRY: str = "in"
    REMOTIVE_ENABLED: bool = False
    ARBEITNOW_ENABLED: bool = False
    GREENHOUSE_BOARDS: list[str] = Field(default_factory=list)
    LEVER_COMPANIES: list[str] = Field(default_factory=list)
    JOB_PROVIDER_TIMEOUT_SECONDS: float = 20.0
    DEMO_JOBS_ENABLED: bool = False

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

    @field_validator("CORS_ORIGINS", "GREENHOUSE_BOARDS", "LEVER_COMPANIES", mode="before")
    @classmethod
    def _split_csv(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return v  # let pydantic parse JSON
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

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
            if getattr(self, name).get_secret_value() in ("", "change-me-in-env"):
                raise RuntimeError(f"{name} must be set to a strong value in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
