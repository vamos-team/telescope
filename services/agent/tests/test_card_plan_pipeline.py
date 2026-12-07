from datetime import date

import pytest
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError

from analysis.retrieval import RetrievalError
from card_plan.pipeline import ACCOUNTS, NO_COMPANY, make_card_plan_pipeline
from card_plan.retrieval import make_sources
from tests.test_card_plan_gather import fake_sources

CTX = JobContext(job_id="j", as_of_date=date(2025, 12, 31), allowed_document_version_ids=frozenset({"88"}),
                 data_version=DataVersionScope(id=1, duckdb_path="x", embed="m@c"), allowed_document_keys={"88": "ir:x@1"})
ALLOWED = [{"document_id": "30", "document_version_id": "88"}]


class FakeLLM:
    def __init__(self, companies=("SKT",)):
        self.calls = 0
        self.companies = list(companies)

    def __call__(self, messages, schema):
        self.calls += 1
        if "picks" in schema.get("properties", {}):
            return {"picks": [{"id": i, "reason": "관련"} for i in ("t1", "t2", "c1", "d1")]}
        return {"companies": self.companies, "periods": ["2025Q3"], "accounts": ["op_income"],
                "keywords": ["해킹"], "query": "SKT 해킹 영향"}


def test_pipeline_end_to_end_with_fakes():
    fn = make_card_plan_pipeline(FakeLLM(), fake_sources(), ACCOUNTS)
    out = fn(CTX, {"prompt": "SKT 해킹 사태로 영업이익 감소", "card_plan_run_id": "7", "allowed_documents": ALLOWED,
                   "canvas": None})
    assert set(out) == {"cards", "links", "meta"}
    assert [c["kind"] for c in out["cards"]] == ["table", "table", "dash", "doc", "compare"]
    assert out["links"] == [{"source": "p4", "target": "p5"}]
    assert len({c["key"] for c in out["cards"]}) == len(out["cards"]) <= 30


def test_pipeline_no_company_is_empty_success():
    llm = FakeLLM(companies=["삼성"])
    out = make_card_plan_pipeline(llm, fake_sources(), ACCOUNTS)(CTX, {"prompt": "삼성 실적", "allowed_documents": [],
                                                                       "canvas": None})
    assert out == {"cards": [], "links": [], "meta": {"warnings": [NO_COMPANY], "droppedPicks": 0, "skippedExisting": 0}}
    assert NO_COMPANY == "문장에서 회사(SKT, KT, LG유플러스, SK브로드밴드)를 찾지 못했습니다."
    assert llm.calls == 1


def test_pipeline_calls_llm_twice():
    llm = FakeLLM()
    make_card_plan_pipeline(llm, fake_sources(), ACCOUNTS)(CTX, {"prompt": "SKT 영업이익", "allowed_documents": ALLOWED,
                                                                 "canvas": None})
    assert llm.calls == 2


def test_pipeline_needs_as_of_date():
    ctx = JobContext(job_id="j", as_of_date=None, allowed_document_version_ids=frozenset())
    with pytest.raises(PipelineError, match="기준 시점이 없습니다."):
        make_card_plan_pipeline(FakeLLM(), fake_sources(), ACCOUNTS)(ctx, {"prompt": "SKT", "allowed_documents": []})


class RecordingClient:
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def call(self, ctx, tool, args):
        self.calls.append((ctx, tool, args))
        if self.fail:
            raise RetrievalError(self.fail, {"code": self.fail})
        return {"rows": [], "articles": []}


def test_make_sources_passes_tool_names():
    client = RecordingClient()
    src = make_sources(client, embedder=None)
    src.news(CTX, {"corp_code": "00159023", "keywords": ["해킹"]})
    src.financials(CTX, {"corp_code": "00159023", "accounts": ["op_income"]})
    assert [c[1] for c in client.calls] == ["search_news", "query_financials"]
    assert src.search(CTX, "q", "SKT", None) == []


def test_make_sources_turns_retrieval_errors_into_pipeline_error():
    src = make_sources(RecordingClient(fail="INVALID_SCOPE"), embedder=None)
    with pytest.raises(PipelineError):
        src.financials(CTX, {"corp_code": "00159023", "accounts": ["op_income"]})


def test_make_sources_news_failure_is_unavailable_not_error():
    src = make_sources(RecordingClient(fail="INTERNAL"), embedder=None)
    assert src.news(CTX, {"corp_code": "00159023", "keywords": ["해킹"]}) == {"articles": [], "unavailable": True}


def test_make_sources_news_timeout_is_unavailable():
    class Slow(RecordingClient):
        def call(self, ctx, tool, args):
            raise TimeoutError
    assert make_sources(Slow(), embedder=None).news(CTX, {"corp_code": "x", "keywords": ["k"]})["unavailable"] is True
