"""Centralized typed application configuration using pydantic-settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "Operiq AI"
    app_version: str = "0.1.0"
    log_level: str = "INFO"
    backend_host: str = "127.0.0.1"
    backend_port: int = Field(default=8000, ge=1, le=65535)

    # Security & Auth
    jwt_secret_key: SecretStr = Field(
        default=SecretStr("dev-only-insecure-secret-change-me-32bytes-min")
    )
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=60, ge=5, le=1440)
    jwt_issuer: str = "nexus-ai"
    jwt_audience: str = "nexus-ai-client"
    cookie_name: str = "nexus_access_token"
    csrf_cookie_name: str = "nexus_csrf_token"
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    demo_seed_password: SecretStr = Field(default=SecretStr(""))
    login_rate_limit_max_attempts: int = Field(default=5, ge=1, le=100)
    login_rate_limit_window_seconds: int = Field(default=60, ge=10, le=3600)
    login_rate_limit_cooldown_seconds: int = Field(default=120, ge=5, le=3600)

    # Database & Storage
    database_url: str = Field(
        default=f"sqlite+aiosqlite:///{(REPO_ROOT / 'data' / 'nexus.db').as_posix()}"
    )
    upload_dir: str = Field(default=str(REPO_ROOT / "data" / "documents"))
    chroma_persist_dir: str = Field(default=str(REPO_ROOT / "data" / "chroma_db"))
    max_upload_size_mb: int = Field(default=10, ge=1, le=50)

    # LLM Provider (OpenAI-compatible)
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: SecretStr = Field(default=SecretStr(""))
    llm_model: str = "llama-3.3-70b-versatile"
    llm_timeout_seconds: float = Field(default=30.0, gt=0)
    llm_temperature: float = Field(default=0.1, ge=0.0, le=2.0)

    # Read-only synthetic-data agent pilot
    agent_enabled: bool = False
    agent_max_tools: int = Field(default=4, ge=1, le=4)
    agent_max_provider_calls: int = Field(default=4, ge=1, le=4)
    agent_timeout_seconds: float = Field(default=45, gt=0, le=45)
    agent_max_concurrent: int = Field(default=2, ge=1, le=4)

    # Embeddings & RAG
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_cache_dir: str = Field(default=str(REPO_ROOT / "data" / "model_cache"))
    rag_chunk_size: int = Field(default=1600, ge=200, le=8000)
    rag_chunk_overlap: int = Field(default=200, ge=0, le=2000)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_relevance_threshold: float = Field(default=0.58, ge=0.0, le=1.0)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_dir_path(self) -> Path:
        raw = Path(self.upload_dir)
        return raw if raw.is_absolute() else (BACKEND_ROOT / raw).resolve()

    @property
    def chroma_dir_path(self) -> Path:
        raw = Path(self.chroma_persist_dir)
        return raw if raw.is_absolute() else (BACKEND_ROOT / raw).resolve()

    @property
    def embedding_cache_dir_path(self) -> Path:
        raw = Path(self.embedding_cache_dir)
        return raw if raw.is_absolute() else (BACKEND_ROOT / raw).resolve()

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def llm_configured(self) -> bool:
        key = self.llm_api_key.get_secret_value().strip()
        return bool(key) and not key.lower().startswith("your-")

    @model_validator(mode="after")
    def _validate_production_security(self) -> "Settings":
        if self.app_env == "production":
            secret = self.jwt_secret_key.get_secret_value().strip()
            if (
                len(secret) < 32
                or secret.startswith("dev-only-")
                or secret.startswith("change-me-")
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong 32+ character secret in production."
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
