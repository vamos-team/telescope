from datetime import date

import pytest

from config import Settings
from errors import DocumentsUnavailable, InvalidQuery
from stores.chroma.documents import DocumentStore
from tests.conftest import QUERY

AS_OF = date(2026, 12, 31)


@pytest.fixture
def store(chroma_path) -> DocumentStore:
    return DocumentStore(Settings(internal_api_key="k", chroma_local_path=str(chroma_path)))


def test_only_allowed_documents(store) -> None:
    hits = store.search(QUERY, ("41", "42"), AS_OF, 10)
    assert {h["document_version_id"] for h in hits} == {"41", "42"}


def test_empty_allowed_list_is_empty_result(store) -> None:
    assert store.search(QUERY, (), AS_OF, 10) == []


def test_as_of_hides_later_documents(store) -> None:
    hits = store.search(QUERY, ("41", "42", "44"), date(2026, 1, 31), 10)
    assert {h["document_version_id"] for h in hits} == {"42"}


def test_nearest_first_and_cites(store) -> None:
    hits = store.search(QUERY, ("41", "42"), AS_OF, 10)
    first = hits[0]
    assert (first["document_version_id"], first["page"]) == ("41", 3)
    assert first["cite"] == "[doc:41]" and first["published_date"] == "2026-02-10"
    assert [h["page"] for h in hits[:2]] == [3, 2]
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)


def test_top_k_and_company(store) -> None:
    assert len(store.search(QUERY, ("41", "42", "43"), AS_OF, 1)) == 1
    hits = store.search(QUERY, ("41", "42", "43"), AS_OF, 10, corp_code="KT")
    assert {h["document_version_id"] for h in hits} == {"42"}


def test_wrong_dimension_is_invalid_query(store) -> None:
    with pytest.raises(InvalidQuery):
        store.search([1.0, 0.0], ("41",), AS_OF, 5)


def test_not_configured_is_unavailable() -> None:
    with pytest.raises(DocumentsUnavailable):
        DocumentStore(Settings(internal_api_key="k")).search(QUERY, ("41",), AS_OF, 5)
