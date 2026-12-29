from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient


def register(client: TestClient, suffix: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"education-{suffix}@example.com",
            "password": "correct horse battery staple",
            "display_name": f"Teacher {suffix}",
            "tenant_name": f"Tenant {suffix}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("classco_csrf")
    assert token is not None
    return {"X-CSRF-Token": token}


def create_student(client: TestClient, name: str = "Ada Lovelace") -> dict:
    response = client.post(
        "/api/v1/students",
        headers=csrf_headers(client),
        json={"full_name": name, "phone": "  +989121234567  ", "tags": ["math"]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_class(client: TestClient, title: str = "Algebra") -> dict:
    response = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client),
        json={"title": title, "subject": "Math", "start_date": "2026-01-01"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_student_crud_pagination_filter_and_archive(client: TestClient) -> None:
    register(client, str(uuid4()))
    student = create_student(client)
    assert student["phone"] == "+989121234567"

    second = create_student(client, "Grace Hopper")
    listed = client.get("/api/v1/students?limit=1&offset=0")
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert len(listed.json()["items"]) == 1

    filtered = client.get("/api/v1/students?search=Grace")
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["items"]] == [second["id"]]

    updated = client.patch(
        f"/api/v1/students/{student['id']}",
        headers=csrf_headers(client),
        json={"notes": "Needs slower explanations.", "status": "paused"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "paused"

    archived = client.post(
        f"/api/v1/students/{student['id']}/archive", headers=csrf_headers(client)
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert client.get(f"/api/v1/students/{student['id']}").status_code == 200
    assert client.get("/api/v1/students").json()["total"] == 1

    restored = client.post(
        f"/api/v1/students/{student['id']}/restore", headers=csrf_headers(client)
    )
    assert restored.status_code == 200
    assert restored.json()["status"] == "active"


def test_class_enrollment_lifecycle_and_private_constraint(client: TestClient) -> None:
    register(client, str(uuid4()))
    first_student = create_student(client, "Student One")
    second_student = create_student(client, "Student Two")
    teaching_class = create_class(client)

    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client),
        json={"student_id": first_student["id"], "started_on": "2026-01-02"},
    )
    assert enrollment.status_code == 201, enrollment.text
    assert enrollment.json()["student_id"] == first_student["id"]

    duplicate_active = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client),
        json={"student_id": second_student["id"]},
    )
    assert duplicate_active.status_code == 409
    assert duplicate_active.json()["error"]["code"] == "CLASS_ALREADY_ENROLLED"

    listed = client.get(f"/api/v1/classes/{teaching_class['id']}/enrollments")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    ended = client.delete(
        f"/api/v1/classes/{teaching_class['id']}/enrollments/{enrollment.json()['id']}",
        headers=csrf_headers(client),
    )
    assert ended.status_code == 204

    replacement = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client),
        json={"student_id": second_student["id"]},
    )
    assert replacement.status_code == 201

    archived_class = client.post(
        f"/api/v1/classes/{teaching_class['id']}/archive", headers=csrf_headers(client)
    )
    assert archived_class.status_code == 200
    assert archived_class.json()["status"] == "archived"


def test_tenant_isolation_and_csrf_for_education_resources(client: TestClient) -> None:
    register(client, str(uuid4()))
    student_a = create_student(client, "Tenant A Student")
    class_a = create_class(client, "Tenant A Class")
    tenant_a_ids = {student_a["id"], class_a["id"]}

    client.cookies.clear()
    register(client, str(uuid4()))
    student_b = create_student(client, "Tenant B Student")
    class_b = create_class(client, "Tenant B Class")

    for resource_type, resource_id in (("students", student_a["id"]), ("classes", class_a["id"])):
        assert client.get(f"/api/v1/{resource_type}/{resource_id}").status_code == 404

    assert (
        client.patch(
            f"/api/v1/students/{student_a['id']}",
            headers=csrf_headers(client),
            json={"full_name": "stolen"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/classes/{class_a['id']}/archive", headers=csrf_headers(client)
        ).status_code
        == 404
    )

    cross_tenant_enrollment = client.post(
        f"/api/v1/classes/{class_b['id']}/enrollments",
        headers=csrf_headers(client),
        json={"student_id": student_a["id"]},
    )
    assert cross_tenant_enrollment.status_code == 404

    assert (
        client.post(
            f"/api/v1/classes/{class_b['id']}/enrollments",
            json={"student_id": student_b["id"]},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/students").json()["total"] == 1
    assert not tenant_a_ids.intersection(
        {item["id"] for item in client.get("/api/v1/students").json()["items"]}
    )


def test_education_validation_and_unauthorized_requests(client: TestClient) -> None:
    assert client.get("/api/v1/students").status_code == 401
    register(client, str(uuid4()))

    invalid_student = client.post(
        "/api/v1/students", headers=csrf_headers(client), json={"full_name": ""}
    )
    assert invalid_student.status_code == 422
    assert invalid_student.json()["error"]["code"] == "VALIDATION_ERROR"

    invalid_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client),
        json={"title": "Invalid", "start_date": "2026-02-01", "end_date": "2026-01-01"},
    )
    assert invalid_class.status_code == 422
    assert invalid_class.json()["error"]["code"] == "VALIDATION_ERROR"

    valid_class = create_class(client, "Date Validation")
    invalid_update = client.patch(
        f"/api/v1/classes/{valid_class['id']}",
        headers=csrf_headers(client),
        json={"end_date": "2025-01-01"},
    )
    assert invalid_update.status_code == 422
    assert invalid_update.json()["error"]["code"] == "VALIDATION_ERROR"
