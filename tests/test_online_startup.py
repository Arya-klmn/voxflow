from fastapi.testclient import TestClient
from app.main import create_app


def test_online_startup_and_private_credentials(monkeypatch):
    monkeypatch.setenv("VOXFLOW_PROVIDER", "sarvam")
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-never-exposed")
    monkeypatch.setenv("VOXFLOW_INVITE_CODE", "test-invite-long")
    with TestClient(create_app()) as c:
        assert c.get("/healthz").status_code == 200
        assert c.get("/api/capabilities").status_code == 401
        assert c.post("/api/auth/register", json={"email":"online@example.com","password":"long-password-for-online","invite_code":"test-invite-long"}).status_code == 201
        caps = c.get("/api/capabilities")
        assert caps.status_code == 200
        assert caps.json()["speech"]["provider"] == "sarvam"
        assert caps.json()["translation"]["state"] == "ready"
        assert "test-key-never-exposed" not in caps.text
        assert c.app.state.settings.translation_cache_size == 0
