from fastapi.testclient import TestClient

from nod.app import app
from nod.settings import get_settings


def test_health() -> None:
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "mode": get_settings().mode}
