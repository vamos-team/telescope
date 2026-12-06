def test_metrics는_요청_수와_지연_지표를_내보낸다(api) -> None:
    assert api.get("/health").status_code == 200
    body = api.get("/metrics").text

    assert 'http_server_requests_total{method="GET",route="/health",status="200"}' in body
    assert "http_server_request_duration_seconds_bucket" in body


def test_metrics는_내부_키_없이_읽는다(api) -> None:
    assert api.get("/metrics", headers={"X-Internal-Api-Key": ""}).status_code == 200
