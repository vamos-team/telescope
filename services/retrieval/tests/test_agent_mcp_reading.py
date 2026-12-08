"""카드 구성 에이전트용 읽기 도구(#615): 공시 표 찾기, 주석 표 찾기, 문서 목차·본문 단위·본문 낱말 찾기."""
import pytest

from agent_mcp.tools.document_units import (
    MAX_UNIT_CHARS,
    find_in_document,
    get_document_unit,
    list_document_units,
)
from errors import DocumentNotAllowed, InvalidQuery, UnitNotFound
from tests.test_agent_mcp import SCOPE, _call, _error, _run, server  # noqa: F401  (server는 모듈 fixture)


def test_new_tools_are_listed(server) -> None:  # noqa: F811
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    async def go():
        async with Client(StreamableHttpTransport(f"{server}/mcp/", headers=SCOPE)) as c:
            return await c.list_tools()
    names = {t.name for t in _run(go())}
    assert {"search_filing_tables", "list_note_tables", "list_document_units", "get_document_unit",
            "find_in_document"} <= names


def test_search_filing_tables_returns_matched_rows(server) -> None:  # noqa: F811
    got = _run(_call(server, "search_filing_tables", {"q": "영업이익"})).structured_content
    assert got["data_version_id"] == 1
    assert got["tables"]
    first = got["tables"][0]
    assert set(first) == {"table_id", "company", "title", "basis", "period", "unit", "score", "rows"}
    assert first["rows"][0]["label"] == "영업이익(손실)"


def test_search_filing_tables_respects_as_of(server) -> None:  # noqa: F811
    early = {**SCOPE, "X-Scope-As-Of-Date": "2000-01-01"}
    assert _run(_call(server, "search_filing_tables", {"q": "영업이익"}, early)).structured_content["tables"] == []


def test_list_note_tables_follows_note_number(server) -> None:  # noqa: F811
    got = _run(_call(server, "list_note_tables",
                     {"rcept_no": "20260318000001", "note_no": "12", "basis": "연결"})).structured_content
    assert [t["table_id"] for t in got["tables"]][:2] == ["20260318000001:D822100", "20260318000001:U801500"]
    assert all(t["source"] == "xbrl" and t["basis"] == "연결" for t in got["tables"])
    early = {**SCOPE, "X-Scope-As-Of-Date": "2000-01-01"}
    assert _run(_call(server, "list_note_tables", {"rcept_no": "20260318000001", "note_no": "12", "basis": "연결"},
                      early)).structured_content["tables"] == []
    err = _error(_run(_call(server, "list_note_tables", {"rcept_no": "123", "note_no": "12", "basis": "연결"})))
    assert (err["code"], err["errors"][0]["field"]) == ("INVALID_QUERY", "rcept_no")


# ---- 문서 본문: 저장소를 가짜로 바꿔 함수만 본다 ----

DOC = "ir:skt-2025q2@aaaa"
KEYS = {"41": DOC}


class FakeStore:
    def __init__(self, units: dict[str, tuple[str, str]]):
        self._units = units  # unit_id → (제목, 본문)

    def units(self, doc_version: str):
        assert doc_version == DOC
        return [{"unitId": u, "title": t, "page": int(u[1:])} for u, (t, _) in self._units.items()]

    def unit(self, doc_version: str, unit_id: str):
        assert doc_version == DOC
        if unit_id not in self._units:
            raise UnitNotFound("원문을 찾을 수 없습니다.", unitId=unit_id)
        title, text = self._units[unit_id]
        return {"unitId": unit_id, "title": title, "page": int(unit_id[1:]), "text": text,
                "tableIds": [f"ir:skt-2025q2#t{unit_id[1:]}"]}


STORE = FakeStore({
    "p1": ("1쪽", "2분기 실적 요약\n매출 4조 3,388억원"),
    "p4": ("4쪽", "사이버 침해사고 대응 비용 반영\n유심 무상 교체 비용\n침해사고 관련 고객 보상"),
    "p5": ("5쪽", "유심 교체 진행 현황"),
})


def test_document_units_only_for_allowed_documents() -> None:
    got = list_document_units("41", keys=KEYS, store=STORE)
    assert [u.unit_id for u in got.units] == ["p1", "p4", "p5"]
    with pytest.raises(DocumentNotAllowed):
        list_document_units("99", keys=KEYS, store=STORE)
    with pytest.raises(DocumentNotAllowed):
        get_document_unit("99", "p1", keys=KEYS, store=STORE)
    with pytest.raises(DocumentNotAllowed):
        find_in_document("99", ["유심"], keys=KEYS, store=STORE)


def test_get_document_unit_pages_long_text() -> None:
    long = FakeStore({"p1": ("1쪽", "가" * (MAX_UNIT_CHARS + 10))})
    first = get_document_unit("41", "p1", keys=KEYS, store=long)
    assert (len(first.text), first.truncated, first.next_start_char, first.total_chars) == (
        MAX_UNIT_CHARS, True, MAX_UNIT_CHARS, MAX_UNIT_CHARS + 10)
    rest = get_document_unit("41", "p1", start_char=first.next_start_char, keys=KEYS, store=long)
    assert (len(rest.text), rest.truncated, rest.next_start_char) == (10, False, None)
    assert first.cite == "[doc:41]" and first.table_ids == ["ir:skt-2025q2#t1"]


def test_find_in_document_ranks_units_by_hits() -> None:
    got = find_in_document("41", ["침해", "유심", " "], keys=KEYS, store=STORE)
    assert got.keywords == ["침해", "유심"]
    assert [u.unit_id for u in got.units] == ["p4", "p5"]
    assert got.units[0].lines[0] == "사이버 침해사고 대응 비용 반영"
    assert not got.truncated
    assert find_in_document("41", ["해지"], keys=KEYS, store=STORE).units == []
    with pytest.raises(InvalidQuery):
        find_in_document("41", ["  "], keys=KEYS, store=STORE)
