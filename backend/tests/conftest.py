import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from classco.core.config import Settings
from classco.main import create_app


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment="test",
        database_url=os.environ.get(
            "CLASSCO_DATABASE_URL", "postgresql+asyncpg://classco:classco@localhost:5432/classco"
        ),
        secret_key="test-secret",
        cors_origins=["http://testserver"],
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client
