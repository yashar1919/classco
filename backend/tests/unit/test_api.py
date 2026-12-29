from fastapi import Query

from classco.core.errors import AppError


def test_health_endpoint_returns_service_status(client) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["x-request-id"]


def test_correlation_id_is_preserved(client) -> None:
    request_id = "12345678-1234-4234-8234-123456789012"

    response = client.get("/api/v1/health", headers={"X-Request-ID": request_id})

    assert response.status_code == 200
    assert response.headers["x-request-id"] == request_id


def test_invalid_correlation_id_is_replaced(client) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "invalid"})

    assert response.status_code == 200
    assert response.headers["x-request-id"] != "invalid"


def test_validation_errors_use_public_error_shape(client) -> None:
    app = client.app

    @app.get("/api/v1/test-validation")
    async def test_validation(value: int = Query(...)) -> dict[str, int]:
        return {"value": value}

    response = client.get("/api/v1/test-validation", params={"value": "not-an-int"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert response.json()["error"]["request_id"]


def test_domain_errors_use_public_error_shape(client) -> None:
    app = client.app

    @app.get("/api/v1/test-error")
    async def test_error() -> None:
        raise AppError("TEST_ERROR", "A safe error.")

    response = client.get("/api/v1/test-error")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "TEST_ERROR"
    assert response.json()["error"]["message"] == "A safe error."
