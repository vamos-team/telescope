"""retrieval 응답 → 예측모델 입력 변환과 MCP 클라이언트·LLM·등록을 확인한다. 네트워크와 모델을 쓰지 않는다.

실제 retrieval 연결은 RETRIEVAL_TEST_URL(예: http://127.0.0.1:8765)과 RETRIEVAL_TEST_DUCKDB_PATH가 있을 때만 돈다.
문서 검색(Chroma)까지 실제로 보려면 RETRIEVAL_TEST_EMBED(`모델@커밋`)와 RETRIEVAL_TEST_DOC_KEYS(`번호=doc_version,…`)도 준다.
"""

import asyncio
import json
import os
from datetime import date
from types import MappingProxyType, SimpleNamespace

import pytest
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError
from job_shell.jobs.registry import PipelineRegistry

from prediction import register as R
from prediction import sources as S
from prediction.llm import LLM_FAILED, make_openai_llm
from prediction.pipeline import Fetched, Target
from prediction.retrieval import RetrievalClient, RetrievalError, _tool_error

TARGET = Target("017670", "SK텔레콤", "61220", "00159023")
DV = DataVersionScope(id=3, duckdb_path="duckdb/finance-3.duckdb", embed="skala3-telescope/kf_deberta_ft-finale@abc")
CTX = JobContext(job_id="j1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"41", "42"}),
                 data_version=DV, allowed_document_keys=MappingProxyType({"41": "ir:00159023:q4@aaa"}))
CLAIMS = [{"text": "AI DC 감가상각 증가분은 하반기부터 반영된다"}, {"text": "AI DC 감가상각 증가분은 하반기부터 반영된다"},
          {"text": "  "}]


class FakeClient:
    """RetrievalClient.run과 같은 모양. 도구 이름 → 응답(dict 또는 RetrievalError)."""

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    def run(self, ctx, work):
        async def call(name, args):
            self.calls.append((name, args))
            answer = self.answers[name]
            answer = answer(args) if callable(answer) else answer
            if isinstance(answer, Exception):
                raise answer
            return answer

        return asyncio.run(work(call))


class FakeEmbedder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []

    def encode(self, embed, texts):
        self.calls.append((embed, texts))
        return [[0.1, 0.2] for _ in texts]


def _hit(**kw) -> dict:
    h = {"document_version_id": "41", "doc_version": "ir:00159023:q4@aaa", "doc_type": "IR", "company": "SKT",
         "published_date": "2026-02-10", "table_ids": [], "cite": "[doc:41]", "score": 0.8,
         "text": "AI DC 가동률이 80%로 올랐다. 감가상각비는 하반기부터 늘어난다.\n3"}
    h.update(kw)
    return h


TABLE = {"table_id": "ir:00159023:q4#t3", "document_version_id": "41", "doc_type": "IR", "published_date": "2026-02-10",
         "cite": "[doc:41]", "row_labels": ["", "매출", "영업이익", "(단위: 억원)"],
         "rows": [["", "4Q24", "4Q25"], ["매출", "44,000", "45,100"], ["영업이익", "2,400", ""], ["(단위: 억원)", "", ""]]}


def test_fin_rows_map_fields_and_skip_empty_values():
    resp = {"rows": [
        {"quarter": "2025Q4", "account": "revenue", "value": 1.7e13, "cite": "[t#r0c0]", "rcept_date": "2026-03-18"},
        {"quarter": "2025Q3", "account": "revenue", "value": 1.2e13, "cite": None, "rcept_date": "2025-11-14"},
        {"quarter": "2025Q2", "account": "revenue", "value": None, "cite": None, "rcept_date": None},
        {"quarter": "2025Q4", "account": "unknown", "value": 1.0, "cite": "[x]", "rcept_date": "2026-03-18"},
    ]}
    got = S.to_fin_rows(resp)
    assert [(r.period, r.cite, r.published_date) for r in got.items] == [
        ("2025Q4", "[t#r0c0]", date(2026, 3, 18)), ("2025Q3", None, date(2025, 11, 14))]
    assert got.warnings == ["근거 표를 찾지 못한 재무 수치 1칸은 인용하지 않습니다"]


def test_fin_source_asks_cumulative_consolidated_12_quarters_by_corp_code():
    client = FakeClient({"query_financials": {"rows": []}})
    S.make_fin_source(client, TARGET)(CTX, None)
    assert client.calls == [("query_financials", {"corp_code": "00159023", "basis": "consolidated",
                                                  "max_quarters": 12, "cumulative": True})]


def test_fin_source_without_data_version_calls_nothing():
    client = FakeClient({})
    ctx = JobContext(job_id="j", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset())
    assert S.make_fin_source(client, TARGET)(ctx, None) == Fetched([], [])
    assert client.calls == []


def test_retrieval_error_becomes_user_message():
    client = FakeClient({"query_financials": RetrievalError("INVALID_SCOPE", "판 헤더가 없습니다")})
    with pytest.raises(PipelineError, match=S.RETRIEVAL_FAILED):
        S.make_fin_source(client, TARGET)(CTX, None)


def test_sentences_split_and_drop_noise():
    assert S.split_sentences("가동률이 80%로 올랐다. 비용은 늘었다!\n3\n\n- 12 -") == ["가동률이 80%로 올랐다.", "비용은 늘었다!"]


def test_ir_hit_becomes_one_chunk_per_sentence():
    chunks = S.hit_chunks(_hit())
    assert [(c.source_type, c.text, c.cite) for c in chunks] == [
        ("IR", "AI DC 가동률이 80%로 올랐다.", "[doc:41]"), ("IR", "감가상각비는 하반기부터 늘어난다.", "[doc:41]")]


def test_news_hit_keeps_only_the_headline():
    chunks = S.hit_chunks(_hit(doc_type="NEWS", text="SKT AI 데이터센터 매출 2배\n본문 첫 문장이 이어진다. 둘째 문장."))
    assert [(c.source_type, c.text) for c in chunks] == [("NEWS", "SKT AI 데이터센터 매출 2배")]


@pytest.mark.parametrize("doc_type", ["DART", "PRELIM"])
def test_disclosure_text_is_citable_only_whole_chunk(doc_type):
    """#497: 공시 본문·잠정실적 글은 모델에 넣지 않고 인용만 한다. 숫자와 기간이 떨어지지 않게 조각 하나 그대로다."""
    chunks = S.hit_chunks(_hit(doc_type=doc_type))
    assert [(c.source_type, c.text, c.cite) for c in chunks] == [
        ("DART", "AI DC 가동률이 80%로 올랐다. 감가상각비는 하반기부터 늘어난다.", "[doc:41]")]


def test_unknown_doc_type_is_dropped():
    assert S.hit_chunks(_hit(doc_type=None)) == []


def test_disclosure_table_rows_are_citable_only():
    chunks = S.table_chunks({**TABLE, "doc_type": "DART"})
    assert {c.source_type for c in chunks} == {"DART"}
    assert [c.cite_text for c in chunks] == ["매출 4Q24 44,000억원, 4Q25 45,100억원", "영업이익 4Q24 2,400억원"]


def test_table_text_hit_is_left_to_table_rows():
    assert S.hit_chunks(_hit(text="매출 | 44,000 | 45,100\n영업이익 | 2,400", table_ids=["t3"])) == []


def test_table_rows_become_ir_table_chunks():
    chunks = S.table_chunks(TABLE)
    assert [(c.source_type, c.text, c.values) for c in chunks] == [
        ("IR_TABLE", "매출", ["44,000", "45,100"]), ("IR_TABLE", "영업이익", ["2,400"])]
    # LLM·인용 가능 목록에는 칸마다 열(분기)과 표 단위를 붙인다. 빈 칸(영업이익 4Q25)은 만들지 않는다
    assert [c.cite_text for c in chunks] == ["매출 4Q24 44,000억원, 4Q25 45,100억원", "영업이익 4Q24 2,400억원"]


def test_table_cells_give_column_and_unit_first():
    """retrieval이 cells(열 경로·칸 단위)를 주면 그것을 쓴다. 비율 열에는 표 단위를 붙이지 않는다."""
    table = {**TABLE, "unit": "십억원", "row_labels": ["", "매출"], "rows": [["", "3Q25", "YoY"], ["매출", "4,510", "1.2"]],
             "cells": [{"r": 1, "c": 1, "col_path": ["2025", "3Q25"], "unit": None, "value": 4510.0},
                       {"r": 1, "c": 2, "col_path": ["YoY"], "unit": "%", "value": 1.2}]}
    assert [c.cite_text for c in S.table_chunks(table)] == ["매출 2025년 3Q25 4,510십억원, YoY 1.2%"]


# retrieval tests/conftest.py의 문서 표와 같은 모양: 머리 행 칸은 value가 없고, 값 칸만 value·단위·열 경로가 있다
RETRIEVAL_ROWS = [["구분", "2025"], ["AI 데이터센터", "3,500"]]
RETRIEVAL_TABLE = {
    "doc_type": "IR", "published_date": "2026-02-10", "cite": "[doc:41]", "unit": "억원",
    "row_labels": [r[0] for r in RETRIEVAL_ROWS], "rows": RETRIEVAL_ROWS,
    "cells": [{"r": r, "c": c, "col_path": [RETRIEVAL_ROWS[0][c]], "unit": "억원", "period": "2025",
               "value": float(t.replace(",", "")) if r and c else None}
              for r, row in enumerate(RETRIEVAL_ROWS) for c, t in enumerate(row)]}


@pytest.mark.parametrize("table", [RETRIEVAL_TABLE, {k: v for k, v in RETRIEVAL_TABLE.items() if k != "cells"}],
                         ids=["cells", "no-cells"])
def test_header_row_is_not_an_amount(table):
    """리뷰 #403: 머리 행 ["구분", "2025"]이 "구분 2025 2025억원"이 되면 표에 없는 2025억원이 근거가 된다."""
    chunks = S.table_chunks(table)
    assert [c.cite_text for c in chunks] == ["구분", "AI 데이터센터 2025년 3,500억원"]
    # 모델 입력은 학습 때 형태 그대로다
    assert [(c.text, c.values) for c in chunks] == [("구분", ["2025"]), ("AI 데이터센터", ["3,500"])]


def test_doc_source_searches_each_claim_once_in_target_company_and_opens_tables():
    client = FakeClient({"search_documents": {"hits": [_hit(table_ids=[TABLE["table_id"]]), _hit(doc_type="DART",
                                                                                                 text="공시 본문 주석 문장입니다")]},
                         "get_document_table": TABLE})
    embedder = FakeEmbedder()
    got = S.make_doc_source(client, embedder, TARGET)(CTX, [], CLAIMS)

    assert embedder.calls == [(DV.embed, ["AI DC 감가상각 증가분은 하반기부터 반영된다"])]
    names = [n for n, _ in client.calls]
    assert names == ["search_documents", "get_document_table"]
    assert client.calls[0][1] == {"query_embedding": [0.1, 0.2], "top_k": S.TOP_K, "corp_code": "00159023"}
    assert {c.source_type for c in got.items} == {"IR", "IR_TABLE", "DART"}
    assert [c.text for c in got.items if c.source_type == "DART"] == ["공시 본문 주석 문장입니다"]
    assert got.warnings == ["공시 본문·주석 조각 1개는 모델에 넣지 않고 인용 근거로만 씁니다"]


@pytest.mark.parametrize("ctx", [
    JobContext(job_id="j", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"41"}), data_version=DV),
    JobContext(job_id="j", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"41"}),
               data_version=DataVersionScope(id=3, duckdb_path="x.duckdb"),
               allowed_document_keys=MappingProxyType({"41": "k@v"})),
])
def test_doc_source_does_not_search_without_public_documents_or_embed_model(ctx):
    client, embedder = FakeClient({}), FakeEmbedder()
    assert S.make_doc_source(client, embedder, TARGET)(ctx, [], CLAIMS) == Fetched([], [])
    assert client.calls == [] and embedder.calls == []


def test_client_headers_are_the_fixed_scope_plus_internal_key():
    headers = RetrievalClient("http://r:8000", "secret").headers(CTX)
    assert headers["X-Internal-Api-Key"] == "secret"
    assert headers["X-Scope-Duckdb-Path"] == DV.duckdb_path and headers["X-Scope-Embed"] == DV.embed
    assert headers["X-Scope-Allowed-Document-Keys"] == "41=ir:00159023:q4@aaa"


def test_tool_error_reads_code_from_json_body():
    result = SimpleNamespace(content=[SimpleNamespace(text=json.dumps({"code": "EMBED_MISMATCH", "message": "다름"}))])
    err = _tool_error("search_documents", result)
    assert (err.code, err.message) == ("EMBED_MISMATCH", "다름")
    assert _tool_error("x", SimpleNamespace(content=[SimpleNamespace(text="boom")])).code == "UNKNOWN"


def test_unreachable_retrieval_is_retrieval_error():
    client = RetrievalClient("http://127.0.0.1:9", "k", timeout_seconds=2)

    async def work(call):
        return await call("query_financials", {"corp_code": "SKT"})

    with pytest.raises(RetrievalError) as e:
        client.run(CTX, work)
    assert e.value.code == "UNAVAILABLE"


class FakeOpenAI:
    def __init__(self, content=None, error=None) -> None:
        self.kw = None
        self.content, self.error = content, error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.kw = kw
        if self.error:
            raise self.error
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))])


def test_openai_llm_asks_for_the_schema_and_parses_json():
    client = FakeOpenAI(content='{"questions": []}')
    llm = make_openai_llm(client, "gpt-x")
    assert llm([{"role": "user", "content": "hi"}], {"type": "object"}) == {"questions": []}
    assert client.kw["model"] == "gpt-x"
    assert client.kw["response_format"]["json_schema"]["schema"] == {"type": "object"}
    # JSON이 아니면 문자열을 그대로 넘겨 generate_questions가 다시 부르게 한다
    assert make_openai_llm(FakeOpenAI(content="not json"), "m")([], {}) == "not json"


def test_openai_failure_is_pipeline_error():
    with pytest.raises(PipelineError, match=LLM_FAILED):
        make_openai_llm(FakeOpenAI(error=TimeoutError()), "m")([], {})


def test_register_adds_prediction_and_analysis(monkeypatch):
    """agent 서버의 등록 함수는 하나라 검토(ANALYSIS)도 함께 붙인다(#357)."""
    monkeypatch.setenv("RETRIEVAL_SERVICE_BASE_URL", "http://r:8000/")
    monkeypatch.setenv("INTERNAL_API_KEY", "k")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("MODEL_SERVER_URL", "http://m:8000")
    monkeypatch.setattr(R, "load_predictor", lambda client=None: ("fake", lambda inp: None))
    registry = PipelineRegistry()
    R.register(registry)
    assert registry.supports(JobType.PREDICTION) and registry.supports(JobType.ANALYSIS)


def test_register_fails_at_startup_without_model_server_url(monkeypatch):
    monkeypatch.setenv("RETRIEVAL_SERVICE_BASE_URL", "http://r:8000/")
    monkeypatch.setenv("INTERNAL_API_KEY", "k")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("MODEL_SERVER_URL", raising=False)
    with pytest.raises(ValueError, match="MODEL_SERVER_URL"):
        R.register(PipelineRegistry())


def test_register_fails_at_startup_without_retrieval_settings(monkeypatch):
    monkeypatch.delenv("RETRIEVAL_SERVICE_BASE_URL", raising=False)
    with pytest.raises(ValueError, match="RETRIEVAL_SERVICE_BASE_URL"):
        R.register(PipelineRegistry())


@pytest.mark.parametrize("value", ["abc", "0", "-3", "1e3"])
def test_register_names_the_bad_bypass_setting(monkeypatch, value):
    monkeypatch.setenv("RETRIEVAL_SERVICE_BASE_URL", "http://r:8000/")
    monkeypatch.setenv("INTERNAL_API_KEY", "k")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("PREDICTION_BYPASS_MAX_CHUNKS", value)
    monkeypatch.setattr(R, "load_predictor", lambda client=None: ("fake", lambda inp: None))
    with pytest.raises(ValueError, match="PREDICTION_BYPASS_MAX_CHUNKS"):
        R.register(PipelineRegistry())


LIVE_URL = os.environ.get("RETRIEVAL_TEST_URL")
LIVE_PATH = os.environ.get("RETRIEVAL_TEST_DUCKDB_PATH")


@pytest.mark.skipif(not (LIVE_URL and LIVE_PATH), reason="RETRIEVAL_TEST_URL·RETRIEVAL_TEST_DUCKDB_PATH가 없다")
def test_live_query_financials():
    ctx = JobContext(job_id="live", as_of_date=date(2026, 6, 30), allowed_document_version_ids=frozenset(),
                     data_version=DataVersionScope(id=1, duckdb_path=LIVE_PATH))
    client = RetrievalClient(LIVE_URL, os.environ.get("RETRIEVAL_TEST_API_KEY") or "local-key")
    got = S.make_fin_source(client, TARGET)(ctx, None)
    assert got.items and all(r.published_date <= ctx.as_of_date for r in got.items)
    assert {r.account for r in got.items} >= {"revenue", "op_income"}


LIVE_EMBED = os.environ.get("RETRIEVAL_TEST_EMBED")
LIVE_DOC_KEYS = dict(kv.split("=", 1) for kv in (os.environ.get("RETRIEVAL_TEST_DOC_KEYS") or "").split(",") if kv)


@pytest.mark.skipif(not (LIVE_URL and LIVE_PATH and LIVE_EMBED and LIVE_DOC_KEYS),
                    reason="RETRIEVAL_TEST_URL·DUCKDB_PATH·EMBED·DOC_KEYS가 없다")
def test_live_doc_source_searches_chroma_and_opens_ir_tables():
    """주장 문장 → 임베딩 → search_documents(Chroma) → get_document_table(DuckDB) → 모델 문장(IR·IR_TABLE)."""
    from prediction.embed import QueryEmbedder

    as_of = date.fromisoformat(os.environ.get("RETRIEVAL_TEST_AS_OF") or "2026-03-31")
    ctx = JobContext(job_id="live", as_of_date=as_of, allowed_document_version_ids=frozenset(LIVE_DOC_KEYS),
                     data_version=DataVersionScope(id=1, duckdb_path=LIVE_PATH, embed=LIVE_EMBED),
                     allowed_document_keys=MappingProxyType(LIVE_DOC_KEYS))
    client = RetrievalClient(LIVE_URL, os.environ.get("RETRIEVAL_TEST_API_KEY") or "local-key")
    claims = [{"text": "AI 데이터센터 매출이 성장하며 수익성이 개선된다"}, {"text": "감가상각비와 설비투자(CAPEX) 부담이 커진다"}]
    got = S.make_doc_source(client, QueryEmbedder(), TARGET)(ctx, [], claims)

    kinds = {c.source_type for c in got.items}
    assert {"IR", "IR_TABLE"} <= kinds, kinds
    assert all(c.cite.strip("[]").removeprefix("doc:") in LIVE_DOC_KEYS for c in got.items)
    assert all(c.published_date <= as_of for c in got.items)  # 기준 시점 뒤 문서는 retrieval이 거른다
    assert all(c.values for c in got.items if c.source_type == "IR_TABLE")


def test_doc_source_opens_only_document_table_ids():
    filing = [f"20260310000412:D21000{i}" for i in range(S.MAX_TABLES)]
    client = FakeClient({"search_documents": {"hits": [_hit(doc_type="DART", table_ids=[*filing, TABLE["table_id"]])]},
                         "get_document_table": TABLE})
    S.make_doc_source(client, FakeEmbedder(), TARGET)(CTX, [], CLAIMS)
    assert [a["table_id"] for n, a in client.calls if n == "get_document_table"] == [TABLE["table_id"]]


@pytest.mark.parametrize("code", S.TABLE_SKIP_CODES)
def test_doc_source_skips_a_table_it_cannot_open(code):
    client = FakeClient({
        "search_documents": {"hits": [_hit(table_ids=["ir:00159023:q4#t9", TABLE["table_id"]])]},
        "get_document_table": lambda a: TABLE if a["table_id"] == TABLE["table_id"] else RetrievalError(code, "없음"),
    })
    got = S.make_doc_source(client, FakeEmbedder(), TARGET)(CTX, [], CLAIMS)
    assert "IR_TABLE" in {c.source_type for c in got.items}


def test_doc_source_fails_on_other_table_errors():
    client = FakeClient({"search_documents": {"hits": [_hit(table_ids=[TABLE["table_id"]])]},
                         "get_document_table": RetrievalError("UNAVAILABLE", "연결 실패")})
    with pytest.raises(PipelineError):
        S.make_doc_source(client, FakeEmbedder(), TARGET)(CTX, [], CLAIMS)
