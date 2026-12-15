from fastapi.testclient import TestClient

from api.app.main import app


def test_health():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "level": None}


def test_web_app_origin_is_allowed():
    origin = "http://localhost:5173"
    response = TestClient(app).get("/health", headers={"Origin": origin})
    assert response.headers["access-control-allow-origin"] == origin
