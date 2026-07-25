from __future__ import annotations

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.knowledge.vector_store import VectorStore


def test_health_endpoint_returns_status_and_request_id() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")
    payload = response.json()
    assert payload["code"] == 0
    assert "status" in payload["data"]
    assert {"postgres", "redis", "neo4j", "chroma", "minio"} <= payload["data"].keys()


def test_health_live_endpoint_returns_ok() -> None:
    client = TestClient(app)
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "ok"


def test_metrics_endpoint_exposes_prometheus_payload() -> None:
    client = TestClient(app)
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "dataagent_http_requests_total" in response.text


def test_vector_store_ping_uses_lightweight_heartbeat(monkeypatch) -> None:
    calls = {"heartbeat": 0, "collection": 0}

    class DummyClient:
        def heartbeat(self) -> int:
            calls["heartbeat"] += 1
            return 1

    store = VectorStore()
    monkeypatch.setattr(store, "_ensure_client", lambda: DummyClient())

    def fail_collection_init():
        calls["collection"] += 1
        raise AssertionError("ping() should not initialize collections")

    monkeypatch.setattr(store, "_ensure_collection", fail_collection_init)

    assert store.ping() is True
    assert calls["heartbeat"] == 1
    assert calls["collection"] == 0
