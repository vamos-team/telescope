"""검토 문서 검색 연결(#497) 시험. retrieval `search_documents`·`get_document_table` 응답 모양(docs/ai/api-spec.md
3.5·3.6)을 흉내 낸 FastMCP 서버를 메모리 안에서 붙인다."""

import json
from datetime import date
from types import MappingProxyType

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError

from analysis.retrieval import SEARCH_FAILED_MESSAGE, RetrievalClient, document_search_source

AS_OF = date(2026, 3, 31)
EMBED = "skala3-telescope/kf_deberta_ft-finale@abc"
DV = DataVersionScope(id=3, duckdb_path="duckdb/finance-3.duckdb", embed=EMBED)
KEYS = MappingProxyType({"88": "dart:20260310000412@3f9a1c2b7d4e", "41": "ir:00159023:2025Q4@aaa"})

NOTE_TABLE = {
    "table_id": "dart:20260310000412#t7", "document_version_id": "88", "doc_version": KEYS["88"],
    "document_key": "dart:20260310000412", "doc_type": "DART", "corp_code": "00159023", "rcept_no": "20260310000412",
    "period": "2025Q4", "published_date": "2026-03-10", "page": 0, "section_path": ["주석", "유형자산"],
    "title": "유형자산 취득", "unit": "백만원", "origin": "code", "n_rows": 2, "n_cols": 2,
    "rows": [["구분", "2025"], ["AI 데이터센터", "360,000"]], "row_labels": ["구분", "AI 데이터센터"],
    "cells": [{"r": 1, "c": 1, "row_label": "AI 데이터센터", "row_path": [], "col_path": ["2025"], "text": "360,000",
               "value": 360000.0, "value_base": 3.6e11, "unit": "백만원", "period": "2025"}],
    "total_rows": 2, "truncated": False, "cite": "[doc:88]",
}


def hit(**kw):
    h = {"document_version_id": "88", "doc_version": KEYS["88"], "document_key": "dart:20260310000412",
         "company": "SK텔레콤", "doc_type": "DART", "period": "2025Q4", "published_date": "2026-03-10",
         "unit_id": "u1", "page": 0, "section": "주석 12. 유형자산", "table_ids": [],
         "text": "회사는 AI 데이터센터 설비를 취득하였으며 내용연수 8년으로 정액 상각합니다.", "score": 0.81, "cite": "[doc:88]"}
    h.update(kw)
    return h


class Fake:
    def __init__(self, hits=None, search_error=None, table_error=None):
        self.headers: list[dict[str, str]] = []
        self.calls: list[tuple[str, dict]] = []
        server = FastMCP("fake-retrieval")

        @server.tool
        def search_documents(query_embedding: list[float], top_k: int = 8, corp_code: str | None = None) -> dict:
            self.calls.append(("search_documents", {"top_k": top_k, "corp_code": corp_code}))
            if search_error:
                raise ToolError(json.dumps({"code": search_error, "message": "가짜 오류"}))
            return {"as_of_date": AS_OF.isoformat(), "hits": hits if hits is not None else [hit()], "missing_documents": []}

        @server.tool
        def get_document_table(table_id: str, max_rows: int | None = None) -> dict:
            self.calls.append(("get_document_table", {"table_id": table_id}))
            if table_error:
                raise ToolError(json.dumps({"code": table_error, "message": "가짜 오류"}))
            return NOTE_TABLE

        self.server = server

    def __call__(self, headers):
        self.headers.append(headers)
        return self.server


class Encoder:
    def __init__(self, fail=False):
        self.calls: list[tuple[str, list[str]]] = []
        self.fail = fail

    def encode(self, embed, texts):
        self.calls.append((embed, texts))
        if self.fail:
            raise RuntimeError("model-server down")
        return [[0.1, 0.2] for _ in texts]


def ctx(keys=KEYS, dv=DV) -> JobContext:
    return JobContext(job_id="j", as_of_date=AS_OF, allowed_document_version_ids=frozenset({"88", "41", "51"}),
                      data_version=dv, allowed_document_keys=keys)


def search(fake, encoder=None, job=None, company="SKT", query="AI DC 감가상각"):
    client = RetrievalClient("http://unused/mcp", "k", connect=fake)
    return document_search_source(client, encoder or Encoder())(job or ctx(), query, ["41", "51", "88"], company)


def test_disclosure_hit_becomes_disclosure_chunk_with_scope_headers():
    fake, enc = Fake(), Encoder()
    [chunk] = search(fake, enc)
    assert enc.calls == [(EMBED, ["AI DC 감가상각"])]  # 판의 임베딩 모델로 만든다
    assert fake.calls == [("search_documents", {"top_k": 8, "corp_code": "00159023"})]
    h = fake.headers[0]
    assert h["X-Scope-Embed"] == EMBED and h["X-Scope-As-Of-Date"] == "2026-03-31"
    assert h["X-Scope-Allowed-Document-Keys"] == f"41={KEYS['41']},88={KEYS['88']}"
    assert (chunk.source, chunk.company, chunk.document_version_id) == ("공시", "SKT", "88")
    assert chunk.title == "SKT 2025Q4 공시 · 주석 12. 유형자산"
    assert chunk.published_date == date(2026, 3, 10)


def test_note_table_is_opened_and_appended_with_units():
    fake = Fake(hits=[hit(table_ids=[NOTE_TABLE["table_id"]])])
    [chunk] = search(fake)
    assert ("get_document_table", {"table_id": NOTE_TABLE["table_id"]}) in fake.calls
    assert chunk.text.endswith("표 유형자산 취득: 구분; AI 데이터센터 2025년 360,000백만원")


def test_table_only_hit_is_replaced_by_table_text():
    fake = Fake(hits=[hit(text="구분 | 2025\nAI 데이터센터 | 360,000", table_ids=[NOTE_TABLE["table_id"]])])
    [chunk] = search(fake)
    assert chunk.text.startswith("표 유형자산 취득:") and "|" not in chunk.text


@pytest.mark.parametrize(("doc_type", "source"), [("IR", "IR"), ("NEWS", "뉴스"), ("PRELIM", "공시")])
def test_doc_types_map_to_evidence_sources(doc_type, source):
    [chunk] = search(Fake(hits=[hit(doc_type=doc_type)]))
    assert chunk.source == source


def test_unknown_doc_type_is_dropped():
    assert search(Fake(hits=[hit(doc_type="MEMO")])) == []


@pytest.mark.parametrize("company", ["SKB", None])
def test_skb_or_unknown_company_searches_without_corp_filter(company):
    fake = Fake()
    search(fake, company=company)
    assert fake.calls[0][1]["corp_code"] is None


@pytest.mark.parametrize("job", [ctx(keys=MappingProxyType({})), ctx(dv=None),
                                 ctx(dv=DataVersionScope(id=3, duckdb_path="x.duckdb"))],
                         ids=["no-public-docs", "no-data-version", "no-embed"])
def test_no_search_without_public_documents_or_embed_model(job):
    fake, enc = Fake(), Encoder()
    assert search(fake, enc, job) == []
    assert fake.headers == [] and enc.calls == []  # 다른 범위로 되돌려 찾지 않는다


def test_empty_result_stays_empty():
    assert search(Fake(hits=[])) == []


@pytest.mark.parametrize("code", ["TABLE_NOT_FOUND", "DOCUMENT_NOT_ALLOWED"])
def test_missing_table_is_skipped(code):
    [chunk] = search(Fake(hits=[hit(table_ids=[NOTE_TABLE["table_id"]])], table_error=code))
    assert "표" not in chunk.text


def test_other_table_error_fails_job():
    with pytest.raises(PipelineError) as e:
        search(Fake(hits=[hit(table_ids=[NOTE_TABLE["table_id"]])], table_error="DATA_VERSION_NOT_FOUND"))
    assert e.value.user_message == SEARCH_FAILED_MESSAGE


@pytest.mark.parametrize("code", ["EMBED_MISMATCH", "INVALID_QUERY"])
def test_search_error_fails_job(code):
    with pytest.raises(PipelineError) as e:
        search(Fake(search_error=code))
    assert e.value.user_message == SEARCH_FAILED_MESSAGE


def test_embedding_failure_fails_job():
    with pytest.raises(PipelineError):
        search(Fake(), Encoder(fail=True))


# ---------- 그래프: 공시 본문 근거 ----------

def test_disclosure_text_and_ir_are_cross_evidence_in_graph():
    from analysis.sources import Chunk
    from test_analysis_graph import FakeLLM, FakeSources, claim, run

    class WithNote(FakeSources):
        def search(self, ctx, query, allowed, company=None):
            self.searches.append((query, allowed, company))
            return [Chunk(document_version_id="60", title="SKT 2026Q1 공시 · 주석 12. 유형자산", source="공시", company="SKT",
                          text="AI 데이터센터 설비는 하반기 가동을 목표로 취득 중입니다.", published_date=date(2026, 5, 2))]

    seen = {}

    def judge(data, _):
        if data["claim"]["id"] != "m1.0":
            return {"evidence": [], "verdict": "부족", "need": None, "nextQuery": None}
        seen.update({c["cite"]: c for c in data["candidates"]})
        picks = [c for c in data["candidates"] if c["cite"] in ("[doc:60]", "[doc:41]")]
        return {"evidence": [{"cite": c["cite"], "fit": "하반기 가동을 밝힘", "ok": True} for c in picks],
                "verdict": "충분", "need": None, "nextQuery": None}

    sources = WithNote()
    result, *_ = run(FakeLLM(judge=judge), sources)
    assert seen["[doc:60]"]["source"] == "공시" and seen["[doc:60]"]["kind"] == "문서 글"
    assert sources.searches[0][2] == "SKT"  # 주장 회사로 검색을 좁힌다
    c = claim(result, "m1.0")
    assert {e["cite"]: e["source"] for e in c["evidence"]} == {"[doc:60]": "공시", "[doc:41]": "IR"}
    assert (c["verdict"], c["basis"]) == ("충분", "fact")
