from datetime import date

import pytest

from config import Settings
from errors import DocumentNotAllowed, DocumentsUnavailable, EmbedMismatch, InvalidQuery, TableNotFound
from stores.chroma.documents import DocumentStore, _of_period
from stores.duckdb.doc_tables import get_document_table
from tests.conftest import EMBED, KEYS, OLD_41, OTHER_EMBED, QUERY

AS_OF = date(2026, 12, 31)


def keys(*ids: str) -> dict[str, str]:
    return {i: KEYS[i] for i in ids}


@pytest.fixture
def store(chroma_path) -> DocumentStore:
    return DocumentStore(Settings(internal_api_key="k", chroma_local_path=str(chroma_path)))


def test_only_allowed_versions(store) -> None:
    got = store.search(QUERY, keys("41", "42"), EMBED, AS_OF, 10)
    assert {h["document_version_id"] for h in got["hits"]} == {"41", "42"}
    assert {h["doc_version"] for h in got["hits"]} == {KEYS["41"], KEYS["42"]}
    assert got["missing_documents"] == []


def test_old_version_of_same_document_is_not_searched(store) -> None:
    texts = [h["text"] for h in store.search(QUERY, keys("41"), EMBED, AS_OF, 10)["hits"]]
    assert "AI 데이터센터 매출 옛 문장" not in texts
    got = store.search(QUERY, {"41": OLD_41}, EMBED, AS_OF, 10)
    assert [h["text"] for h in got["hits"]] == ["AI 데이터센터 매출 옛 문장"]


def test_empty_keys_is_empty_result(store) -> None:
    assert store.search(QUERY, {}, EMBED, AS_OF, 10) == {"hits": [], "missing_documents": []}


def test_as_of_hides_later_documents(store) -> None:
    hits = store.search(QUERY, keys("41", "42", "44"), EMBED, date(2026, 1, 31), 10)["hits"]
    assert {h["document_version_id"] for h in hits} == {"42"}


def test_nearest_first_and_cites(store) -> None:
    hits = store.search(QUERY, keys("41", "42"), EMBED, AS_OF, 10)["hits"]
    first = hits[0]
    assert (first["document_version_id"], first["page"], first["unit_id"]) == ("41", 3, "u3")
    assert first["cite"] == "[doc:41]" and first["published_date"] == "2026-02-10"
    assert first["table_ids"] == ["ir:skt-2025q4#t3"] and hits[1]["table_ids"] == []
    assert [h["page"] for h in hits[:2]] == [3, 2]
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)


def test_top_k_and_company(store) -> None:
    assert len(store.search(QUERY, keys("41", "42", "43"), EMBED, AS_OF, 1)["hits"]) == 1
    hits = store.search(QUERY, keys("41", "42", "43"), EMBED, AS_OF, 10, corp_code="KT")["hits"]
    assert {h["document_version_id"] for h in hits} == {"42"}


@pytest.mark.parametrize("period", ["2025Q4", "2025", "Q4"])
def test_period_keeps_matching_documents(store, period) -> None:
    hits = store.search(QUERY, keys("41", "42"), EMBED, AS_OF, 10, period=period)["hits"]
    assert {h["document_version_id"] for h in hits} == {"41", "42"}


def test_period_without_documents_is_empty_without_fallback(store) -> None:
    assert store.search(QUERY, keys("41", "42"), EMBED, AS_OF, 10, period="2025Q3")["hits"] == []


@pytest.mark.parametrize("period,as_of,corp,expected", [
    ("2025Q3", AS_OF, None, ["a25q3", "b25q3"]),
    ("2025", AS_OF, None, ["a25q4"]),
    ("Q3", AS_OF, None, ["a26q3"]),
    ("Q3", date(2026, 6, 30), None, ["a25q3", "b25q3"]),
    ("Q3", AS_OF, "00190321", ["b25q3"]),
    ("2027", AS_OF, None, []),
])
def test_of_period_picks_latest_matching_quarter(period, as_of, corp, expected) -> None:
    stored = {
        "a25q3": {"period": "2025Q3", "published_date": 20251105, "corp_code": "00159023"},
        "b25q3": {"period": "2025Q3", "published_date": 20251107, "corp_code": "00190321"},
        "a25q4": {"period": "2025Q4", "published_date": 20260205, "corp_code": "00159023"},
        "a26q3": {"period": "2026Q3", "published_date": 20261105, "corp_code": "00159023"},
    }
    assert _of_period(sorted(stored), stored, period, as_of, corp) == expected


def test_missing_documents_are_listed(store) -> None:
    got = store.search(QUERY, keys("41", "46"), EMBED, AS_OF, 10)
    assert got["missing_documents"] == [{"document_version_id": "46", "doc_version": KEYS["46"]}]
    assert {h["document_version_id"] for h in got["hits"]} == {"41"}


def test_embed_mismatch(store) -> None:
    with pytest.raises(EmbedMismatch) as e:
        store.search(QUERY, keys("41", "45"), EMBED, AS_OF, 10)
    assert e.value.extra["documents"] == [
        {"document_version_id": "45", "doc_version": KEYS["45"], "embed": OTHER_EMBED}
    ]


def test_wrong_dimension_is_invalid_query(store) -> None:
    with pytest.raises(InvalidQuery):
        store.search([1.0, 0.0], keys("41"), EMBED, AS_OF, 5)


def test_not_configured_is_unavailable() -> None:
    with pytest.raises(DocumentsUnavailable):
        DocumentStore(Settings(internal_api_key="k")).search(QUERY, keys("41"), EMBED, AS_OF, 5)


def test_document_table(cur) -> None:
    t = get_document_table(cur, "ir:skt-2025q4#t3", KEYS, AS_OF, max_rows=2)
    assert (t["document_version_id"], t["doc_version"], t["cite"]) == ("41", KEYS["41"], "[doc:41]")
    assert t["rows"] == [["구분", "2025"], ["AI 데이터센터", "3,500"]]
    assert (t["total_rows"], t["truncated"], t["published_date"]) == (3, True, "2026-02-10")
    assert {(c["r"], c["c"]) for c in t["cells"]} == {(0, 0), (0, 1), (1, 0), (1, 1)}
    cell = next(c for c in t["cells"] if (c["r"], c["c"]) == (1, 1))
    assert (cell["value"], cell["value_base"], cell["col_path"]) == (3500.0, 3.5e11, ["2025"])


@pytest.mark.parametrize("table_id,error", [
    ("ir:skt-2026q4#t1", TableNotFound),        # 기준 시점 뒤 발행
    ("ir:skt-2023q4#v12-0", DocumentNotAllowed),  # 허용되지 않은 내용 버전
    ("ir:skt-2025q4#t99", TableNotFound),
    ("20260318000001:D320000", TableNotFound),  # 공시 재무제표 표 번호는 get_filing_table로
])
def test_document_table_errors(cur, table_id, error) -> None:
    with pytest.raises(error):
        get_document_table(cur, table_id, KEYS, AS_OF)
