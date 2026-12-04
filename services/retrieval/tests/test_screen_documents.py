"""화면용 원문 조회(#436): 문서의 절·쪽 목록과 본문, 원문 표."""
import chromadb
import pytest
from fastapi.testclient import TestClient

from config import Settings
from main import create_app
from stores.chroma.documents import UNITS
from tests.conftest import API_KEY, VERSION

DART = "dart:20260318000001@aaaa11112222"
OLD = "dart:20260318000001@0000aaaa0000"


@pytest.fixture
def docs(tmp_path, data_root):
    """적재와 같은 모양(id = 내용 버전|단위 번호)으로 원문을 넣고 앱을 띄운다."""
    col = chromadb.PersistentClient(path=str(tmp_path)).get_or_create_collection(UNITS, embedding_function=None)
    rows = [(DART, "s10", "II. 사업의 내용", "열째 절", ""), (DART, "s2", "I. 회사의 개요", "둘째 절", "dart:20260318000001#t3,20260318000001:D210000"),
            (OLD, "s2", "I. 회사의 개요", "옛 내용", "")]
    col.add(ids=[f"{v}|{v.split('@')[0]}#{u}" for v, u, *_ in rows], embeddings=[[1.0, 0.0]] * len(rows),
            documents=[r[3] for r in rows],
            metadatas=[{"doc_version": v, "unit_id": f"{v.split('@')[0]}#{u}", "unit_title": title, "page": 0, "table_ids": tables}
                       for v, u, title, _, tables in rows])
    app = create_app(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root), chroma_local_path=str(tmp_path)))
    with TestClient(app) as c:
        c.headers["X-Internal-Api-Key"] = API_KEY
        yield lambda path, **body: c.post(f"/internal/v1/documents/{path}", json=body)


def test_units_are_listed_in_document_order_for_that_version_only(docs) -> None:
    assert docs("units", docVersion=DART).json() == {"data": [
        {"unitId": "s2", "title": "I. 회사의 개요", "page": None}, {"unitId": "s10", "title": "II. 사업의 내용", "page": None}]}
    assert docs("units", docVersion="dart:1@x").json() == {"data": []}


def test_unit_returns_text_and_tables(docs) -> None:
    assert docs("unit", docVersion=DART, unitId="s2").json() == {
        "unitId": "s2", "title": "I. 회사의 개요", "page": None, "text": "둘째 절",
        "tableIds": ["dart:20260318000001#t3", "20260318000001:D210000"]}
    missing = docs("unit", docVersion=DART, unitId="s99")
    assert (missing.status_code, missing.json()["code"]) == (404, "UNIT_NOT_FOUND")
    assert docs("unit", docVersion=DART, unitId="../s2").status_code == 422


def test_document_table_is_plain_text_grid(docs) -> None:
    got = docs("table", dataVersion=VERSION, tableId="ir:skt-2025q4#t3").json()
    assert got == {"tableId": "ir:skt-2025q4#t3", "title": "사업별 매출", "unit": "억원", "origin": "code",
                   "rows": [["구분", "2025"], ["AI 데이터센터", "3,500"], ["무선", "1,200"]], "dataset": {"dataVersionId": 1}}
    for table_id in ("ir:skt-2025q4#t99", "20260318000001:D210000"):
        missing = docs("table", dataVersion=VERSION, tableId=table_id)
        assert (missing.status_code, missing.json()["code"]) == (404, "TABLE_NOT_FOUND")


def test_units_without_store_are_unavailable(api) -> None:
    res = api.post("/internal/v1/documents/units", json={"docVersion": DART})
    assert (res.status_code, res.json()["code"]) == (503, "DOCUMENTS_UNAVAILABLE")
