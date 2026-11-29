"""retrieval 스모크 테스트. 외부(DuckDB·Chroma) 연결 없이 라우팅·인증·검증만 확인한다.
스토어 생성자는 lazy라 실제 조회는 아직 미구현(501)이다 — 그 501은 '조회 성공'이 아니라
'미구현 뼈대'를 뜻하며, 조회 기능이 붙으면 이 테스트는 수정 대상이다."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from config import Settings
from main import create_app

API_KEY = "test-internal-key"


@pytest.fixture
def client() -> TestClient:
    app = create_app(Settings(internal_api_key=API_KEY))
    with TestClient(app) as c:
        yield c


def _search_body() -> dict:
    return {
        "query": "통신 3사 매출",
        "as_of_date": date(2026, 1, 1).isoformat(),
        "allowed_document_ids": ["doc-1"],
    }


def test_health_ok(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_missing_api_key_rejected(client: TestClient) -> None:
    # 내부 API 키가 없으면 본문이 유효해도 거절한다(401).
    res = client.post("/mcp/v1/documents/search", json=_search_body())
    assert res.status_code == 401


def test_invalid_body_rejected(client: TestClient) -> None:
    # 인증을 통과한 뒤 필수 필드(allowed_document_ids)가 빠지면 검증 실패(422).
    body = _search_body()
    del body["allowed_document_ids"]
    res = client.post(
        "/mcp/v1/documents/search", json=body, headers={"X-Internal-Api-Key": API_KEY}
    )
    assert res.status_code == 422


def test_search_not_implemented_yet(client: TestClient) -> None:
    # 인증·검증을 통과하면 스토어에 닿지만 조회 로직이 아직 없어 501(미구현 뼈대)이다.
    res = client.post(
        "/mcp/v1/documents/search",
        json=_search_body(),
        headers={"X-Internal-Api-Key": API_KEY},
    )
    assert res.status_code == 501
