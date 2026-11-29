"""Synthetic account helper for opt-in local API tests."""
from uuid import UUID, uuid4

from fastapi.testclient import TestClient


def account():
    from backend.app.main import app

    client = TestClient(app)
    response = client.post(
        "/api/v1/auth/register",
        json={"email": f"portfolio-{uuid4()}@example.com", "password": "SyntheticPass123!"},
    )
    assert response.status_code == 201, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return client, UUID(response.json()["user"]["id"])
