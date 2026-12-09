"""검토 문서 검색의 원문 표 열기(#497)와 공시 원문 근거의 판정(C안, #450) 시험.

검색 연결 자체(범위 헤더, 회사 좁히기, 시간 예산)는 test_analysis_retrieval.py가 본다. 여기서는 #497이 더한 것만 본다.
"""

from datetime import date
from types import MappingProxyType

import pytest
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError

from analysis.retrieval import MAX_TABLES_PER_SEARCH, RetrievalError, document_search

KEYS = MappingProxyType({"88": "dart:20260310000412@3f9a1c2b7d4e"})
TID = "dart:20260310000412#t7"
NOTE_TABLE = {
    "table_id": TID, "document_version_id": "88", "doc_type": "DART", "published_date": "2026-03-10",
    "title": "유형자산 취득", "unit": "백만원", "rows": [["구분", "2025"], ["AI 데이터센터", "360,000"]],
    "row_labels": ["구분", "AI 데이터센터"],
    "cells": [{"r": 1, "c": 1, "col_path": ["2025"], "unit": "백만원", "value": 360000.0}],
    "cite": "[doc:88]",
}


def hit(**kw):
    h = {"document_version_id": "88", "doc_version": KEYS["88"], "company": "SKT", "doc_type": "DART",
         "period": "2025Q4", "published_date": "2026-03-10", "table_ids": [TID], "cite": "[doc:88]",
         "text": "회사는 AI 데이터센터 설비를 취득하였으며 내용연수 8년으로 정액 상각합니다."}
    h.update(kw)
    return h


class Client:
    """search_documents와 get_document_table만 흉내 낸다. 표 오류 코드를 정할 수 있다."""

    timeout = 60.0

    def __init__(self, hits, table_error=None):
        self.hits = hits
        self.table_error = table_error
        self.calls: list[tuple[str, dict]] = []

    def call(self, ctx, tool, args, *, timeout=None):
        self.calls.append((tool, args))
        if tool == "search_documents":
            return {"hits": self.hits}
        if self.table_error:
            raise RetrievalError(self.table_error, {"code": self.table_error})
        return {**NOTE_TABLE, "table_id": args["table_id"]}


class Embedder:
    def encode(self, embed, texts):
        return [[0.1, 0.2] for _ in texts]


def ctx():
    return JobContext(job_id="j", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"88"}),
                      data_version=DataVersionScope(id=3, duckdb_path="x.duckdb", embed="m@c"),
                      allowed_document_keys=KEYS)


def search(client, **kw):
    return document_search(client, Embedder())(ctx(), "AI DC 감가상각", "SKT", None, **kw)


def test_note_table_is_opened_and_appended_with_units():
    client = Client([hit()])
    [chunk] = search(client)
    assert ("get_document_table", {"table_id": TID, "max_rows": 40}) in client.calls
    assert chunk.text.startswith("회사는 AI 데이터센터")
    assert chunk.text.endswith("표 유형자산 취득: 구분; AI 데이터센터 2025년 360,000백만원")


def test_table_only_hit_is_replaced_by_table_text():
    [chunk] = search(Client([hit(text="구분 | 2025\nAI 데이터센터 | 360,000")]))
    assert chunk.text.startswith("표 유형자산 취득:") and "|" not in chunk.text


def test_tables_are_capped_per_search():
    client = Client([hit(table_ids=[f"{TID}{i}" for i in range(MAX_TABLES_PER_SEARCH + 2)])])
    search(client)
    assert sum(1 for t, _ in client.calls if t == "get_document_table") == MAX_TABLES_PER_SEARCH


def test_tables_of_unsupported_hits_are_not_opened():
    client = Client([hit(doc_type="NEWS")])
    assert search(client) == []
    assert [t for t, _ in client.calls] == ["search_documents"]


@pytest.mark.parametrize("code", ["TABLE_NOT_FOUND", "DOCUMENT_NOT_ALLOWED"])
def test_missing_table_is_skipped(code):
    [chunk] = search(Client([hit()], table_error=code))
    assert "표" not in chunk.text


def test_other_table_error_fails_search():
    with pytest.raises(PipelineError):
        search(Client([hit()], table_error="DATA_VERSION_NOT_FOUND"))


def test_used_up_budget_skips_tables_not_search(monkeypatch):
    """표는 근거 글을 보태는 것이라, 시간 예산이 다 되면 검색 결과를 버리지 않고 표만 열지 않는다."""
    import analysis.retrieval as R

    clock = iter([100.0, 100.0, 100.0, 200.0, 200.0])
    monkeypatch.setattr(R.time, "monotonic", lambda: next(clock, 200.0))
    client = Client([hit()])
    [chunk] = search(client, timeout=10.0)
    assert [t for t, _ in client.calls] == ["search_documents"]
    assert "표" not in chunk.text


# ---------- 그래프: 공시 원문 근거(C안) ----------

def test_disclosure_text_is_cross_evidence_but_not_disclosure_number():
    """공시 원문 조각과 IR이 함께 주장을 보여도, 공시 숫자(표 셀·대시보드) 근거가 없으면 충분이 아니다(#450 C안)."""
    from analysis.sources import Chunk
    from test_analysis_graph import FakeLLM, FakeSources, claim, run

    class WithNote(FakeSources):
        def search(self, ctx, query, company, versions):
            self.searches.append((query, company, versions))
            return [Chunk(document_version_id="60", title="SKT 공시 원문 2026Q1", source="공시", company="SKT",
                          text="AI 데이터센터 설비는 하반기 가동을 목표로 취득 중입니다.", published_date=date(2026, 5, 2))]

    seen = {}

    def judge(data, _):
        if data["claim"]["id"] != "m1.0":
            return {"evidence": [], "verdict": "부족", "need": None, "nextQuery": None}
        seen.update({c["cite"]: c for c in data["candidates"]})
        picks = [c for c in data["candidates"] if c["cite"] in ("[doc:60]", "[doc:41]")]
        return {"evidence": [{"cite": c["cite"], "fit": "하반기 가동을 밝힘", "ok": True} for c in picks],
                "verdict": "충분", "need": "공시 숫자가 필요합니다.", "nextQuery": None}

    result, *_ = run(FakeLLM(judge=judge), WithNote())
    assert seen["[doc:60]"]["source"] == "공시" and seen["[doc:60]"]["kind"] == "문서 글"
    c = claim(result, "m1.0")
    assert {e["cite"]: e["source"] for e in c["evidence"]} == {"[doc:60]": "공시", "[doc:41]": "IR"}
    assert (c["verdict"], c["basis"]) == ("보통", "fact")  # 코드가 충분을 보통으로 낮춘다


def test_filing_table_ids_are_not_opened_and_do_not_take_the_cap():
    filing = [f"20260310000412:D21000{i}" for i in range(MAX_TABLES_PER_SEARCH)]
    client = Client([hit(table_ids=[*filing, TID])])
    search(client)
    assert [a["table_id"] for t, a in client.calls if t == "get_document_table"] == [TID]


SANCTION_ROWS = "일자 | 조치기관 | 처벌 내용\n2021.2.3 | 방송통신위원회 | 과태료 부과"


def test_table_without_numbers_keeps_the_original_text():
    class TextTable(Client):
        def call(self, ctx, tool, args, *, timeout=None):
            if tool == "search_documents":
                return {"hits": self.hits}
            return {**NOTE_TABLE, "rows": [ln.split(" | ") for ln in SANCTION_ROWS.splitlines()],
                    "row_labels": ["일자", "2021.2.3"],
                    "cells": [{"r": 1, "c": 1, "col_path": ["조치기관"], "unit": None, "value": None}]}

    [chunk] = search(TextTable([hit(text=SANCTION_ROWS)]))
    assert chunk.text == SANCTION_ROWS


def test_text_cells_are_not_replaced_by_table_text():
    original = "구분 | 2025 | 사유\nAI 데이터센터 | 360,000 | 설비 증설"
    [chunk] = search(Client([hit(text=original)]))
    assert chunk.text.startswith(original + " … 표 유형자산 취득:")
