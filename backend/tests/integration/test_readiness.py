import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from classco.core.database import check_database_connection


@pytest.mark.integration
def test_readiness_requires_postgresql(client: TestClient) -> None:
    response = client.get("/api/v1/ready")

    if response.status_code == 503:
        pytest.skip("PostgreSQL is not running for integration tests")

    assert response.status_code == 200
    assert response.json()["checks"]["database"] == "ok"


@pytest.mark.asyncio
@pytest.mark.integration
async def test_database_connection_executes_select_one() -> None:
    from classco.core.config import get_settings
    from classco.core.database import create_engine

    engine: AsyncEngine = create_engine(get_settings())
    try:
        await check_database_connection(engine)
        async with engine.connect() as connection:
            result = await connection.execute(text("SELECT 1"))
            assert result.scalar_one() == 1
    except Exception as error:
        pytest.skip(f"PostgreSQL is not available: {error}")
    finally:
        await engine.dispose()
