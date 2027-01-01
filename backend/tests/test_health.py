from fastapi.testclient import TestClient

from app.db import session
from app.main import app

client = TestClient(app)


def test_health_ok_when_database_is_up(monkeypatch):
    monkeypatch.setattr(session, "database_is_up", lambda: True)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up"}


def test_health_503_when_database_is_unreachable():
    response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "down"}
