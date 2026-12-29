from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_prefix="CLASSCO_",
        case_sensitive=False,
        extra="ignore",
    )

    environment: Literal["development", "test", "staging", "production"] = "development"
    database_url: str = "postgresql+asyncpg://classco:classco@localhost:5432/classco"
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    database_pool_timeout_seconds: float = Field(default=30.0, gt=0)
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    api_title: str = "Classco API"
    api_version: str = "0.1.0"
    secret_key: SecretStr = SecretStr("development-only-secret")
    auth_session_ttl_seconds: int = Field(default=60 * 60 * 24 * 30, ge=300)
    auth_cookie_secure: bool | None = None
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    auth_cookie_domain: str | None = None

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("database_url must use the postgresql+asyncpg scheme")
        return value

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.environment == "production":
            if self.secret_key.get_secret_value() == "development-only-secret":
                raise ValueError("secret_key must be configured in production")
            if not self.cors_origins:
                raise ValueError("cors_origins must be configured in production")
            if self.auth_cookie_secure is False:
                raise ValueError("auth_cookie_secure cannot be disabled in production")
        return self

    @property
    def secure_auth_cookies(self) -> bool:
        return (
            self.auth_cookie_secure
            if self.auth_cookie_secure is not None
            else self.environment == "production"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
