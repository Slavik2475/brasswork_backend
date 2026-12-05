import importlib

from fastapi.testclient import TestClient


def test_asgi_entry_point_reads_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("INPUT_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "review.db"))
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://brasswork-frontend.onrender.com")

    import api.asgi as asgi

    asgi = importlib.reload(asgi)
    client = TestClient(asgi.app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    allowed = client.get(
        "/api/summary", headers={"Origin": "https://brasswork-frontend.onrender.com"}
    )
    assert allowed.headers["access-control-allow-origin"] == "https://brasswork-frontend.onrender.com"

    blocked = client.get("/api/summary", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in blocked.headers


def test_wildcard_origins(tmp_path, monkeypatch):
    monkeypatch.setenv("INPUT_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "review.db"))
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")

    import api.asgi as asgi

    asgi = importlib.reload(asgi)
    client = TestClient(asgi.app)
    response = client.get("/api/summary", headers={"Origin": "https://anywhere.example"})
    assert response.headers["access-control-allow-origin"] == "*"
