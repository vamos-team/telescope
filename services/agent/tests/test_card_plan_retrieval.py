from datetime import date

import pytest
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError

from analysis.retrieval import RetrievalError
from card_plan.gather import SearchUnavailable
from card_plan.retrieval import make_sources

CTX = JobContext(job_id="j", as_of_date=date(2025, 9, 30), allowed_document_version_ids=frozenset({"88"}),
                 data_version=DataVersionScope(id=1, duckdb_path="x", embed="m@c"),
                 allowed_document_keys={"88": "ir:00159023:2025Q2@1"})


class FakeClient:
    def __init__(self, fail=None):
        self.fail = fail or set()
        self.called = []

    def call(self, ctx, name, args, **kw):
        self.called.append(name)
        if name in self.fail:
            raise RetrievalError("RETRIEVAL_UNAVAILABLE", {"code": "RETRIEVAL_UNAVAILABLE", "message": "x"})
        if name == "search_document_tables":
            return {"data_version_id": 1, "tables": [{"table_id": "t"}]}
        return {"hits": []}


class DownEmbedder:
    def encode(self, text):
        raise RuntimeError("모델 서버 연결 실패")


class OkEmbedder:
    def encode(self, text):
        return [0.0, 1.0]


def test_table_search_tool_is_called():
    client = FakeClient()
    body = make_sources(client, OkEmbedder()).tables(CTX, {"corp_code": "00159023", "keywords": ["Anthropic"], "limit": 5})
    assert body["tables"] == [{"table_id": "t"}] and client.called == ["search_document_tables"]


def test_table_search_failure_is_unavailable_not_job_failure():
    body = make_sources(FakeClient(fail={"search_document_tables"}), OkEmbedder()).tables(
        CTX, {"corp_code": "00159023", "keywords": ["Anthropic"], "limit": 5})
    assert body == {"tables": [], "unavailable": True}


@pytest.mark.parametrize("client,embedder", [
    (FakeClient(), DownEmbedder()),                             # 임베딩 실패
    (FakeClient(fail={"search_documents"}), OkEmbedder()),      # retrieval 문서 검색 실패
])
def test_document_search_failure_becomes_search_unavailable(client, embedder):
    with pytest.raises(SearchUnavailable):
        make_sources(client, embedder).search(CTX, "SKT Anthropic 투자", "SKT", None)


def test_financials_failure_still_fails_job():
    with pytest.raises(PipelineError):
        make_sources(FakeClient(fail={"query_financials"}), OkEmbedder()).financials(CTX, {})
