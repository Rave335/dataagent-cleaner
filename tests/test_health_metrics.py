from __future__ import annotations

from fastapi.testclient import TestClient

from backend.api.main import app


def test_health_endpoint_returns_status_and_request_id() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")
    payload = response.json()
    assert "status" in payload
    assert {"postgres", "redis", "neo4j", "chroma"} <= payload.keys()


def test_metrics_endpoint_exposes_prometheus_payload() -> None:
    client = TestClient(app)
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "dataagent_http_requests_total" in response.text
