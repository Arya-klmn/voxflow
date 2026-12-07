import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    ("route", "body"),
    [
        ("login", {"email": "test@example.com", "password": "test-password" * 11}),
        ("register", {"email": "new@example.com", "password": "a-long-test-password", "invite_code": "fixture-code" * 22}),
        ("change-password", {"current_password": "fixture-current-password", "new_password": "short"}),
    ],
)
def test_invalid_auth_fields_are_not_reflected(client, route, body):
    response = client.post(f"/api/auth/{route}", json=body)

    assert response.status_code == 422
    assert response.json() == {"detail": "Check the fields and try again."}
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Pragma"] == "no-cache"


def test_auth_middleware_rejections_are_not_cacheable(client):
    guest = TestClient(client.app)
    for path, response, status in [
        ("/api/auth/me", guest.get("/api/auth/me"), 401),
        ("/api/transcriptions", guest.get("/api/transcriptions"), 401),
        ("/api/auth/logout", client.post("/api/auth/logout", headers={"Origin": "https://another.example"}), 403),
    ]:
        assert response.status_code == status
        assert response.headers["Cache-Control"] == "no-store"
        if path.startswith("/api/auth/"):
            assert response.headers["Pragma"] == "no-cache"
