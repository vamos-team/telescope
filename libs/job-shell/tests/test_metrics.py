from fastapi.testclient import TestClient

from job_shell.main import create_app
from conftest import make_settings


def _client(tmp_path) -> TestClient:
    return TestClient(create_app(make_settings(str(tmp_path / "jobs.db"))))


def test_metrics는_요청_수와_지연과_프로세스_지표를_내보낸다(tmp_path):
    with _client(tmp_path) as client:
        assert client.get("/health").status_code == 200
        body = client.get("/metrics").text

    assert 'http_server_requests_total{method="GET",route="/health",status="200"}' in body
    assert "http_server_request_duration_seconds_bucket" in body
    assert "python_info" in body


def test_metrics_자신의_요청은_세지_않는다(tmp_path):
    with _client(tmp_path) as client:
        client.get("/metrics")
        body = client.get("/metrics").text

    assert 'route="/metrics"' not in body
