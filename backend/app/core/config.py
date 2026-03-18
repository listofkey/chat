from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = Field(default="JianChat API", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    api_prefix: str = Field(default="/api", alias="API_PREFIX")
    database_url: str = Field(
        default="postgresql+psycopg://root:123456@localhost:5432/jianchat",
        alias="DATABASE_URL",
    )
    redis_url: str | None = Field(default=None, alias="REDIS_URL")
    jwt_secret_key: str = Field(default="change-me", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(default=30, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(default=14, alias="REFRESH_TOKEN_EXPIRE_DAYS")
    cors_origins_raw: str = Field(default="http://localhost:5173", alias="CORS_ORIGINS")
    llm_provider: str = Field(
        default="openai-compatible",
        validation_alias=AliasChoices("LLM_PROVIDER", "OPENAI_PROVIDER", "ANTHROPIC_PROVIDER"),
    )
    llm_base_url: str | None = Field(
        default="https://api.ikuncode.cc/v1",
        validation_alias=AliasChoices(
            "LLM_BASE_URL",
            "OPENAI_BASE_URL",
            "OPENAI_API_BASE",
            "ANTHROPIC_BASE_URL",
            "ANTHROPIC_API_URL",
        ),
    )
    llm_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("LLM_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"),
    )
    llm_model: str = Field(
        default="gpt-5.3-codex",
        validation_alias=AliasChoices("LLM_MODEL", "OPENAI_MODEL", "ANTHROPIC_MODEL"),
    )
    llm_max_output_tokens: int = Field(default=4096, alias="LLM_MAX_OUTPUT_TOKENS")
    llm_request_timeout_seconds: int = Field(default=120, alias="LLM_REQUEST_TIMEOUT_SECONDS")
    auto_init_db: bool = Field(default=True, alias="AUTO_INIT_DB")
    context_message_window: int = Field(default=10, alias="CONTEXT_MESSAGE_WINDOW")
    summary_trigger_messages: int = Field(default=16, alias="SUMMARY_TRIGGER_MESSAGES")
    session_cache_ttl_seconds: int = Field(default=1800, alias="SESSION_CACHE_TTL_SECONDS")

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[2] / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]

    @property
    def sql_init_path(self) -> Path:
        return Path(__file__).resolve().parents[3] / "sql" / "chat.sql"


@lru_cache
def get_settings() -> Settings:
    return Settings()
