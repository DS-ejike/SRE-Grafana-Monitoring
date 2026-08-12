import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

from main import app  # noqa: E402

client = TestClient(app)
FAILURE_HEADERS = {"X-Failure-Key": "local-lab-only"}


@pytest.fixture(autouse=True)
def clear_failure_state():
    client.delete("/admin/failure", headers=FAILURE_HEADERS)
    yield
    client.delete("/admin/failure", headers=FAILURE_HEADERS)


def test_readiness_and_liveness_endpoints():
    ready = client.get("/health/ready")
    live = client.get("/health/live")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    assert live.status_code == 200
    assert live.json()["status"] == "alive"


def test_work_endpoint_records_business_and_saturation_metrics():
    response = client.get("/work")
    assert response.status_code == 200
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "app_business_transactions_total" in metrics.text
    assert "app_work_in_progress" in metrics.text
    assert "app_work_capacity" in metrics.text
    assert "app_work_queue_depth" in metrics.text


def test_metrics_contains_red_metrics_and_slo_labels():
    client.get("/")
    response = client.get("/metrics")
    assert "app_http_requests_total" in response.text
    assert "app_http_request_duration_seconds" in response.text
    assert 'slo_eligible="true"' in response.text


def test_failure_admin_endpoint_requires_key():
    response = client.post(
        "/admin/failure",
        json={"mode": "errors", "duration_seconds": 10, "error_rate": 1.0},
    )
    assert response.status_code == 403


def test_error_failure_returns_503_and_can_be_recovered():
    injected = client.post(
        "/admin/failure",
        headers=FAILURE_HEADERS,
        json={"mode": "errors", "duration_seconds": 10, "error_rate": 1.0},
    )
    assert injected.status_code == 200
    assert client.get("/").status_code == 503

    recovered = client.delete("/admin/failure", headers=FAILURE_HEADERS)
    assert recovered.status_code == 200
    assert recovered.json()["mode"] == "none"
    assert client.get("/").status_code == 200


def test_unavailable_failure_breaks_readiness_but_not_liveness():
    client.post(
        "/admin/failure",
        headers=FAILURE_HEADERS,
        json={"mode": "unavailable", "duration_seconds": 10},
    )
    assert client.get("/health/ready").status_code == 503
    assert client.get("/health/live").status_code == 200


def test_latency_failure_increases_observed_duration():
    client.post(
        "/admin/failure",
        headers=FAILURE_HEADERS,
        json={"mode": "latency", "duration_seconds": 10, "latency_seconds": 0.05},
    )
    started = time.perf_counter()
    response = client.get("/")
    elapsed = time.perf_counter() - started
    assert response.status_code == 200
    assert elapsed >= 0.045
