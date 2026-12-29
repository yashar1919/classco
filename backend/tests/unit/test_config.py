import pytest
from pydantic import ValidationError

from classco.core.config import Settings


def test_production_rejects_development_secret() -> None:
    with pytest.raises(ValidationError, match="secret_key"):
        Settings(environment="production")


def test_database_url_requires_async_postgresql() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        Settings(database_url="sqlite+aiosqlite:///test.db")


def test_test_settings_accept_explicit_values() -> None:
    settings = Settings(
        environment="test",
        database_url="postgresql+asyncpg://classco:classco@localhost:5432/classco",
        secret_key="test-secret",
    )
    assert settings.environment == "test"
