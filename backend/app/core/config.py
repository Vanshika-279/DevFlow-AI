"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "DevFlow AI"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = "devflow-insecure-local-dev-secret-change-in-production-64chars!!"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14

    CORS_ORIGINS: str = (
        "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"
    )

    # Default to SQLite in local dev when DATABASE_URL isn't provided;
    # Docker Compose & production set postgresql+psycopg://...
    DATABASE_URL: str = "sqlite:///./devflow_local.db"

    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    USE_CELERY: bool = False

    # AI Provider config: "gemini" | "openai_compatible" | "mock"
    AI_PROVIDER: str = "mock"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"
    GEMINI_EMBEDDING_MODEL: str = "text-embedding-004"

    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4o-mini"

    RAG_CHUNK_SIZE: int = 600
    RAG_CHUNK_OVERLAP: int = 100
    RAG_TOP_K: int = 5

    GITHUB_TOKEN: str = ""
    GITHUB_WEBHOOK_SECRET: str = ""

    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = True

    SEED_DEMO_DATA: bool = True

    UPLOAD_DIR: str = "./uploads"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @property
    def active_ai_provider(self) -> str:
        if self.AI_PROVIDER == "gemini" and self.GEMINI_API_KEY:
            return "gemini"
        if self.AI_PROVIDER == "openai_compatible" and self.OPENAI_API_KEY:
            return "openai_compatible"
        if self.GEMINI_API_KEY and self.AI_PROVIDER == "auto":
            return "gemini"
        if self.OPENAI_API_KEY and self.AI_PROVIDER == "auto":
            return "openai_compatible"
        return "mock"

    @property
    def is_ai_mock(self) -> bool:
        return self.active_ai_provider == "mock"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
