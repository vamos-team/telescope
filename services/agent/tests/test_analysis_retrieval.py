"""retrieval MCP 표 카드 연결 시험. retrieval 응답 모양(docs/ai/api-spec.md 3.3)을 흉내 낸 FastMCP 서버를 메모리 안에서 붙인다."""

import copy
import json
from datetime import date

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError

from analysis import make_analysis_pipeline
from analysis.nodes.expand import NO_PUBLIC_DOC_WARNING, expand
from analysis.retrieval import (
    DOC_FAILED_MESSAGE,
    FAILED_MESSAGE,
    METRIC_OF_CONCEPT,
    METRIC_TAGS,
    SEARCH_FAILED,
    RetrievalClient,
    document_search,
    document_search_many,
    filing_table_source,
    hit_chunk,
    scope_headers,
    table_cells,
    uploaded_document_source,
)
from analysis.sources import CardSkipped, DocFigure, DocInfo, SearchDeadlineExceeded, Sources
from test_analysis_graph import TAGS, FakeLLM

AS_OF = date(2026, 8, 31)
TABLE_ID = "20260814000123:D320000"
DATA_VERSION = {"id": 7, "duckdb_path": "duckdb/finance-7.duckdb"}

# 반기보고서 손익계산서: 3개월 열과 누적 열이 끝 날짜가 같다
TABLE = {
    "table_id": TABLE_ID, "rcept_no": "20260814000123", "corp_code": "00243988", "company": "SK브로드밴드",
    "rcept_date": "2026-08-14", "report_code": "11012", "period": "2026-06-30", "title": "손익계산서",
    "basis": "consolidated", "unit": "원",
    "cols": [
        {"c": 0, "name": "당분기 3개월", "period_type": "duration", "start_date": "2026-04-01", "end_date": "2026-06-30"},
        {"c": 1, "name": "당분기 누적", "period_type": "duration", "start_date": "2026-01-01", "end_date": "2026-06-30"},
        {"c": 2, "name": "전년동기 3개월", "period_type": "duration", "start_date": "2025-04-01", "end_date": "2025-06-30"},
        {"c": 3, "name": "전년동기 누적", "period_type": "duration", "start_date": "2025-01-01", "end_date": "2025-06-30"},
    ],
    "rows": [
        {"r": 0, "label": "영업수익", "concept": "ifrs-full_Revenue", "std_concept": "ifrs-full_Revenue", "depth": 0,
         "path": "", "values": [1_200e9, 2_380e9, 1_100e9, 2_150e9]},
        {"r": 1, "label": "감가상각비", "concept": "ifrs-full_DepreciationExpense",
         "std_concept": "ifrs-full_DepreciationExpense", "depth": 1, "path": "영업비용", "values": [300e9, 610e9, 320e9, 650e9]},
        {"r": 2, "label": "기타", "concept": "entity00243988_Other", "std_concept": None, "depth": 1, "path": "영업비용",
         "values": [5e9, 9e9, None, None]},
    ],
    "total_rows": 3, "truncated": False, "cite_format": f"[{TABLE_ID}#r{{r}}c{{c}}]",
}


UPLOAD = {"document_version_id": "51", "published_date": "2026-03-02", "summary": "2026년 설비투자 예산안. 연간 CapEx를 늘린다.",
          "figures": [{"label": "2026 CapEx 예산", "value": 1.2e12, "unit": "원", "period": "2026", "cite": "[doc:51#f0]"},
                      {"label": "값 없음", "value": None, "unit": "원", "period": "2026", "cite": "[doc:51#f1]"},
                      {"label": "감가상각비 예산", "value": 9e11, "unit": "원", "period": "2026", "cite": "[doc:51#f2]"},
                      {"label": "상반기 CapEx", "value": 5e11, "unit": "원", "period": "2026H1", "cite": "[doc:51#f3]"}],
          "tags": ["capex", "dep"], "cite": "[doc:51]"}


def _hit(vid, doc_type, text="조각 글", company="SKT", period="2026Q1", published="2026-05-08"):
    return {"document_version_id": vid, "doc_version": f"k{vid}@1", "document_key": f"k{vid}", "company": company,
            "doc_type": doc_type, "period": period, "published_date": published, "unit_id": None, "page": 3,
            "section": None, "table_ids": [], "text": text, "score": 0.9, "cite": f"[doc:{vid}]"}


HITS = [_hit("41", "IR"), _hit("42", "DART"), _hit("43", "PRELIM", period=None), _hit("44", "NEWS"), _hit("45", "IR", text=" ")]


def fake_retrieval(searches: list[dict] | None = None) -> FastMCP:
    server = FastMCP("fake-retrieval")

    @server.tool
    def search_documents(query_embedding: list[float], top_k: int = 8, corp_code: str | None = None,
                         period: str | None = None) -> dict:
        if searches is not None:
            searches.append({"query_embedding": query_embedding, "top_k": top_k, "corp_code": corp_code,
                             **({"period": period} if period else {})})
        if corp_code == "00190321":  # KT: 임베딩 모델 불일치를 흉내 낸다
            raise ToolError(json.dumps({"code": "EMBED_MISMATCH", "message": "가짜 오류"}, ensure_ascii=False))
        return {"as_of_date": "2026-08-31", "hits": HITS, "missing_documents": []}

    @server.tool
    def read_uploaded_document(document_version_id: str) -> dict:
        if document_version_id == "51":
            return UPLOAD
        code = {"52": "UPLOAD_NOT_READY", "53": "UPLOAD_INVALID", "54": "UPLOAD_STORE_UNAVAILABLE"}.get(
            document_version_id, "DOCUMENT_NOT_ALLOWED")
        raise ToolError(json.dumps({"code": code, "message": "가짜 오류"}, ensure_ascii=False))

    @server.tool
    def get_filing_table(table_id: str, max_rows: int | None = None) -> dict:
        if table_id == TABLE_ID:
            return TABLE
        code = {"gone": "TABLE_GONE", "boom": "DATA_VERSION_NOT_FOUND"}.get(table_id, "TABLE_NOT_FOUND")
        raise ToolError(json.dumps({"code": code, "message": "가짜 오류"}, ensure_ascii=False))

    return server


class Recorder:
    """MCP 대상 대신 메모리 서버를 돌려주고, 붙인 헤더를 남긴다."""

    def __init__(self):
        self.searches: list[dict] = []
        self.server = fake_retrieval(self.searches)
        self.headers: list[dict[str, str]] = []

    def __call__(self, headers):
        self.headers.append(headers)
        return self.server


def ctx(allowed=("41",), data_version=True) -> JobContext:
    scope = DataVersionScope(id=DATA_VERSION["id"], duckdb_path=DATA_VERSION["duckdb_path"]) if data_version else None
    return JobContext(job_id="job-9", as_of_date=AS_OF,
                      allowed_document_version_ids=None if allowed is None else frozenset(allowed), data_version=scope)


def card(table_id=TABLE_ID, rows=(0, 1, 2), cols=(0, 1, 2, 3), vcol=0, cid="t1"):
    return {"id": cid, "kind": "table", "tableId": table_id, "rows": list(rows), "cols": list(cols), "vcol": vcol,
            "edits": {}}


def payload(*cards):
    return {"analysis_run_id": "run-9", "user_input": "", "data_version": DATA_VERSION, "allowed_documents": [],
            "canvas": {"canvas_id": 1, "last_seq": 1, "quarter": "2026년 2분기", "cards": list(cards), "links": []}}


def run(*cards, recorder=None, llm=None):
    recorder = recorder or Recorder()
    client = RetrievalClient("http://unused/mcp/", "k", connect=recorder)
    sources = Sources(tables=filing_table_source(client), doc_card=lambda *a: None,
                      search=lambda *a: [], tags=TAGS)
    fn = make_analysis_pipeline(llm or FakeLLM(), sources)
    return fn(ctx(), copy.deepcopy(payload(*cards))), recorder


# ---------- 범위 헤더 ----------

def test_scope_headers_come_from_job_only():
    h = scope_headers(ctx(("52", "41")), "k")
    assert h == {"X-Internal-Api-Key": "k", "X-Scope-Job-Id": "job-9", "X-Scope-As-Of-Date": "2026-08-31",
                 "X-Scope-Data-Version-Id": "7", "X-Scope-Duckdb-Path": "duckdb/finance-7.duckdb",
                 "X-Scope-Allowed-Document-Ids": "41,52"}


def test_scope_headers_leave_out_missing_scope():
    h = scope_headers(ctx(None, data_version=False), "k")
    assert set(h) == {"X-Internal-Api-Key", "X-Scope-Job-Id", "X-Scope-As-Of-Date"}
    assert scope_headers(ctx((), data_version=False), "k")["X-Scope-Allowed-Document-Ids"] == ""  # 빈 목록은 허용 문서 0개


def test_from_env_needs_url_and_key(monkeypatch):
    monkeypatch.delenv("RETRIEVAL_SERVICE_BASE_URL", raising=False)
    monkeypatch.setenv("INTERNAL_API_KEY", "k")
    with pytest.raises(RuntimeError):
        RetrievalClient.from_env()


def test_from_env_shares_prediction_settings(monkeypatch):
    """질문 생성과 같은 주소·키·시간 제한 변수를 쓰고, 주소 뒤에 /mcp를 붙여 연결한다."""
    seen = {}
    monkeypatch.setenv("RETRIEVAL_SERVICE_BASE_URL", "http://retrieval:8000/")
    monkeypatch.setenv("INTERNAL_API_KEY", "k")
    monkeypatch.setenv("RETRIEVAL_TIMEOUT_SECONDS", "12")
    monkeypatch.setattr("analysis.retrieval.StreamableHttpTransport",
                        lambda url, headers: seen.update(url=url, headers=headers))
    client = RetrievalClient.from_env()
    client._connect({"X-Internal-Api-Key": "k"})
    assert (seen["url"], client.timeout, client.api_key) == ("http://retrieval:8000/mcp", 12.0, "k")


# ---------- 표 변환 ----------

def test_table_cells_convert_retrieval_shape():
    cells = {(c.row, c.col): c for c in table_cells(TABLE, card(rows=(0, 1), cols=(0, 1)))}
    assert set(cells) == {(0, 0), (0, 1), (1, 0), (1, 1)}  # 카드가 고른 행·열만
    rev = cells[(0, 0)]
    assert (rev.company, rev.basis, rev.period, rev.months, rev.unit) == ("SKB", "연결", "2026Q2", 3, "원")
    assert rev.published_date == date(2026, 8, 14) and rev.label == "영업수익"
    assert cells[(0, 1)].months == 6  # 누적 열
    assert rev.tag == "rev"  # retrieval METRICS ID(D29)
    assert cells[(1, 0)].tag == "dep"


def test_unknown_concept_has_no_tag_and_null_values_pass_through():
    cells = {(c.row, c.col): c for c in table_cells(TABLE, card(rows=(2,), cols=(0, 2)))}
    assert cells[(2, 0)].tag is None
    assert cells[(2, 2)].value is None  # 값 없는 칸은 expand가 버린다


def test_columns_without_quarter_end_or_instant_are_handled():
    table = copy.deepcopy(TABLE)
    table["cols"] = [
        {"c": 0, "name": "당기말", "period_type": "instant", "start_date": None, "end_date": "2026-06-30"},
        {"c": 1, "name": "이상한 열", "period_type": "duration", "start_date": "2026-01-01", "end_date": "2026-05-31"},
        {"c": 2, "name": "2년", "period_type": "duration", "start_date": "2024-07-01", "end_date": "2026-06-30"},
        {"c": 3, "name": "6월 중순", "period_type": "duration", "start_date": "2026-04-01", "end_date": "2026-06-15"},
        {"c": 4, "name": "시작일 없음", "period_type": "duration", "start_date": None, "end_date": "2026-06-30"},
        {"c": 5, "name": "설립일부터", "period_type": "duration", "start_date": "2026-04-15", "end_date": "2026-06-30"},
    ]
    table["rows"][0]["values"] = [1e9] * 6
    cells = {(c.row, c.col): c for c in table_cells(table, card(rows=(0,), cols=(0, 1, 2, 3, 4, 5)))}
    # 분기 말이 아니거나(월·일), 12개월을 넘거나, 시작일이 없거나 1일이 아니어서 길이를 모르는 기간 열은 뺀다
    assert set(cells) == {(0, 0)}
    assert (cells[(0, 0)].period, cells[(0, 0)].months) == ("2026Q2", None)


# ---------- 그래프 연결 ----------

def test_graph_reads_table_through_mcp_with_job_scope():
    result, recorder = run(card(rows=(0, 1), cols=(0, 2), vcol=0))
    assert recorder.headers[0]["X-Scope-Data-Version-Id"] == "7"
    assert recorder.headers[0]["X-Scope-As-Of-Date"] == "2026-08-31"
    facts = {f["text"]: f for f in result["review"]["insights"][0]["facts"]}
    da = facts["SKB 감가상각비: 2Q25 320.0 → 2Q26 300.0십억원 (-6.2%)"]
    assert da["cite"] == f"[{TABLE_ID}#r1c0]" and da["publishedDate"] == "2026-08-14"


def test_moves_never_compare_quarter_with_cumulative():
    # 카드 열 순서: 기준(3개월) 다음이 누적 열이다. 누적 열을 건너뛰고 전년 3개월 열과 비교한다
    result, _ = run(card(rows=(0,), cols=(0, 1, 3, 2), vcol=0))
    [fact] = result["review"]["insights"][0]["facts"]
    assert fact["text"] == "SKB 영업수익: 2Q25 1,100.0 → 2Q26 1,200.0십억원 (+9.1%)"


def test_cumulative_compares_with_cumulative():
    result, _ = run(card(rows=(0,), cols=(1, 2, 3), vcol=1))
    [fact] = result["review"]["insights"][0]["facts"]
    assert fact["text"] == "SKB 영업수익: 2Q25 2,150.0 → 2Q26 2,380.0십억원 (+10.7%)"


@pytest.mark.parametrize(("table_id", "reason"), [("gone", "TABLE_GONE"), ("nope", "TABLE_NOT_FOUND")])
def test_missing_table_skips_card(table_id, reason):
    result, _ = run(card(table_id=table_id), card(cid="t2"))
    assert result["meta"]["skippedCards"] == [{"cardId": "t1", "reason": reason}]
    assert result["review"]["insights"]  # 다른 표 카드는 그대로 펼친다
    assert all(f["cardId"] != "t1" for f in result["review"]["findings"])


def test_other_retrieval_error_fails_job():
    with pytest.raises(PipelineError) as e:
        run(card(table_id="boom"))
    assert e.value.user_message == FAILED_MESSAGE


def test_connection_failure_fails_job():
    def down(headers):
        raise OSError("connection refused")

    with pytest.raises(PipelineError) as e:
        run(card(), recorder=down)
    assert e.value.user_message == FAILED_MESSAGE


# ---------- 문서 수치 기간 ----------

def test_doc_figure_accepts_year_period():
    assert DocFigure(label="2026 CapEx 예산", value=1.2e12, unit="원", period="2026").period == "2026"
    with pytest.raises(ValueError):
        DocFigure(label="x", value=1, unit="원", period="2026H1")


def test_plan_figure_after_as_of_is_kept():
    """문서는 발행일로만 거른다. 기준 시점 전에 발행된 예산안의 연간 계획 값은 쓴다."""
    info = DocInfo(title="2026 설비투자 예산안", source="사내 자료", company="SKT", summary="연간 CapEx 예산을 정했다.",
                   figures=[DocFigure(label="2026 CapEx 예산", value=1.2e12, unit="원", period="2026")])
    sources = Sources(tables=lambda *a: [], doc_card=lambda *a: info, search=lambda *a: [], tags=TAGS)
    body = payload({"id": "d1", "kind": "doc", "docId": "budget"})
    body["allowed_documents"] = [{"document_id": "budget", "document_version_id": "51", "role": "EVIDENCE",
                                  "company": "SKT", "published_date": "2026-03-02"}]
    job = JobContext(job_id="j", as_of_date=date(2026, 6, 30), allowed_document_version_ids=frozenset({"51"}))
    lines = expand({"ctx": job, "payload": body}, sources)["lines"]
    assert lines["[doc:51#f0]"]["value"] == 1200.0 and lines["[doc:51#f0]"]["period"] == "2026"


# ---------- 계정 태그(D29) ----------

def test_metric_tags_follow_retrieval_metrics():
    ids = [t["tag"] for t in METRIC_TAGS]
    assert ids[:5] == ["rev", "op", "ni", "fee", "dep"] and "capex" in ids and "asset" not in ids
    assert len(ids) == len(set(ids))
    assert METRIC_OF_CONCEPT["ifrs-full_DepreciationExpense"] == "dep"
    # KT 연결 CapEx 회사 확장 개념도 capex로 묶는다
    assert METRIC_OF_CONCEPT[
        "entity00190321_AcquisitionOfIntangibleAssetAndInvestmentPropertyOfCashFlowsFromUsedInInvestingActivities"] == "capex"


# ---------- 올린 자료 문서 카드 ----------

def upload_doc(vid="51", doc_version=None):
    return {"document_id": f"up-{vid}", "document_version_id": vid, "role": "BUDGET", "company": "SKT",
            "published_date": "2026-03-02", "doc_version": doc_version}


def read_doc(doc, recorder=None):
    recorder = recorder or Recorder()
    client = RetrievalClient("http://unused/mcp/", "k", connect=recorder)
    job = JobContext(job_id="j", as_of_date=date(2026, 6, 30), allowed_document_version_ids=frozenset({"51", "52", "53", "54"}))
    return uploaded_document_source(client)(job, doc, {"id": "d1", "kind": "doc", "docId": doc["document_id"]}), recorder


def test_uploaded_document_becomes_doc_info():
    info, recorder = read_doc(upload_doc())
    assert recorder.headers[0]["X-Scope-Allowed-Document-Ids"] == "51,52,53,54"
    assert (info.title, info.source, info.company, info.tags) == ("올린 자료 up-51", "사내 자료", "SKT", ["capex", "dep"])
    # 값 없는 수치는 빼고, 남은 수치는 원본 cite 번호를 지킨다
    assert [(f.label, f.index) for f in info.figures] == [("2026 CapEx 예산", 0), ("감가상각비 예산", 2)]
    assert info.skipped_figures == 2  # 값 없음, 받지 않는 기간 형식(2026H1)


@pytest.mark.parametrize(("vid", "reason"), [("52", "UPLOAD_NOT_READY"), ("53", "UPLOAD_INVALID"),
                                             ("99", "DOCUMENT_NOT_ALLOWED")])
def test_unready_upload_skips_card(vid, reason):
    with pytest.raises(CardSkipped) as e:
        read_doc(upload_doc(vid))
    assert e.value.reason == reason


def test_upload_store_failure_fails_job():
    with pytest.raises(PipelineError) as e:
        read_doc(upload_doc("54"))
    assert e.value.user_message == DOC_FAILED_MESSAGE


def test_expand_keeps_figure_cite_numbers():
    client = RetrievalClient("http://unused/mcp/", "k", connect=Recorder())
    sources = Sources(tables=lambda *a: [], doc_card=uploaded_document_source(client), search=lambda *a: [],
                      tags=METRIC_TAGS)
    body = payload({"id": "d1", "kind": "doc", "docId": "up-51"}, {"id": "d2", "kind": "doc", "docId": "up-52"})
    body["allowed_documents"] = [upload_doc("51"), upload_doc("52")]
    job = JobContext(job_id="j", as_of_date=date(2026, 6, 30), allowed_document_version_ids=frozenset({"51", "52"}))
    out = expand({"ctx": job, "payload": body}, sources)
    assert {"[doc:51]", "[doc:51#f0]", "[doc:51#f2]"} == set(out["lines"])
    assert out["lines"]["[doc:51#f2]"]["value"] == 900.0
    assert out["skipped"] == [{"cardId": "d2", "reason": "UPLOAD_NOT_READY"}]
    # 데이터 판이 없어 임베딩 모델이 없는 작업이라 검색 꺼짐 경고가 함께 남는다
    from analysis.nodes.expand import NO_EMBED_WARNING
    assert out["warnings"] == ["올린 자료 up-51의 수치 2개는 값이 없거나 형식이 맞지 않아 뺐습니다.", NO_EMBED_WARNING]


# ---------- 공용 문서 검색 ----------

KEYS = {"41": "k41@1", "42": "k42@1", "43": "k43@1"}


class FakeEmbedder:
    def __init__(self, fail=False):
        self.calls: list[tuple[str, list[str]]] = []
        self.fail = fail

    def encode(self, embed, texts):
        self.calls.append((embed, texts))
        if self.fail:
            raise RuntimeError("모델을 받지 못함")
        return [[0.1, 0.2] for _ in texts]


def search_ctx(keys=KEYS, embed="m@c"):
    return JobContext(job_id="job-9", as_of_date=AS_OF, allowed_document_version_ids=frozenset({*keys, "51"}),
                      data_version=DataVersionScope(7, "duckdb/finance-7.duckdb", embed), allowed_document_keys=keys)


def do_search(company="SKT", versions=None, job=None, embedder=None):
    recorder = Recorder()
    embedder = embedder or FakeEmbedder()
    client = RetrievalClient("http://unused/mcp/", "k", connect=recorder)
    chunks = document_search(client, embedder)(job or search_ctx(), "감가상각비가 늘었다", company, versions)
    return chunks, recorder, embedder


def test_hit_chunk_maps_doc_type():
    ir, dart, prelim = (hit_chunk(h) for h in HITS[:3])
    assert (ir.source, ir.title, ir.document_version_id) == ("IR", "SKT IR 자료 2026Q1", "41")
    assert (dart.source, dart.title) == ("공시", "SKT 공시 원문 2026Q1")
    assert (prelim.source, prelim.title) == ("공시", "SKT 잠정실적")
    assert ir.published_date == date(2026, 5, 8) and ir.company == "SKT" and ir.tags == []
    assert hit_chunk(HITS[3]) is None and hit_chunk(HITS[4]) is None  # 뉴스(#322)·빈 글
    assert hit_chunk({**HITS[0], "doc_type": None}) is None


def test_search_sends_embedding_and_corp_code():
    chunks, recorder, embedder = do_search("SKT")
    assert [c.document_version_id for c in chunks] == ["41", "42", "43"]
    assert embedder.calls == [("m@c", ["감가상각비가 늘었다"])]
    assert recorder.searches == [{"query_embedding": [0.1, 0.2], "top_k": 8, "corp_code": "00159023"}]
    assert recorder.headers[0]["X-Scope-Allowed-Document-Keys"] == "41=k41@1,42=k42@1,43=k43@1"
    for company in ("SKB", None):  # SKB는 SKT 근거도 보므로 회사로 좁히지 않는다
        _, recorder, _ = do_search(company)
        assert recorder.searches[0]["corp_code"] is None


@pytest.mark.parametrize("versions,expected", [(None, "2026Q1"), (["42"], None)])
def test_search_sends_period_written_in_query(versions, expected):
    recorder = Recorder()
    client = RetrievalClient("http://unused/mcp/", "k", connect=recorder)
    document_search(client, FakeEmbedder())(search_ctx(), "2026년 1분기 감가상각비가 늘었다", "SKT", versions)
    assert recorder.searches[0].get("period") == expected  # 사용자가 이은 문서는 기간으로 거르지 않는다


def test_narrowed_search_sends_subset_keys():
    _, recorder, _ = do_search("SKT", versions=["42", "99"])
    h = recorder.headers[0]
    assert h["X-Scope-Allowed-Document-Keys"] == "42=k42@1"  # 허용 밖 번호(99)는 넣지 않는다
    assert h["X-Scope-Allowed-Document-Ids"] == "41,42,43,51"  # 허용 목록은 그대로
    assert recorder.searches[0]["corp_code"] is None  # 사용자가 이은 문서는 회사로 다시 거르지 않는다


@pytest.mark.parametrize(("job", "versions"), [(search_ctx(keys={}), None), (search_ctx(embed=None), None),
                                               (search_ctx(), ["51", "99"])])
def test_search_without_keys_or_embed_does_not_call(job, versions):
    chunks, recorder, embedder = do_search(versions=versions, job=job)
    assert chunks == [] and recorder.headers == [] and embedder.calls == []


def test_search_retrieval_error_fails_job():
    with pytest.raises(PipelineError) as e:
        do_search("KT")
    assert e.value.user_message == SEARCH_FAILED


def test_embed_failure_fails_job():
    with pytest.raises(PipelineError) as e:
        do_search(embedder=FakeEmbedder(fail=True))
    assert e.value.user_message == SEARCH_FAILED


def test_search_empty_hits_is_valid_while_invalid_response_fails():
    class StaticClient:
        def __init__(self, body):
            self.body = body

        def call(self, ctx, tool, args):
            return self.body

    ok_chunks = document_search(StaticClient({"hits": []}), FakeEmbedder())(search_ctx(), "질의", "SKT", None)
    assert ok_chunks == []

    bad_bodies = [
        {},
        {"hits": None},
        {"hits": "not-a-list"},
        {"hits": ["bad-hit"]},
        {"hits": [{**HITS[0], "published_date": "not-a-date"}]},
        {"hits": [{k: v for k, v in HITS[0].items() if k != "document_version_id"}]},
    ]
    for body in bad_bodies:
        with pytest.raises(PipelineError) as e:
            document_search(StaticClient(body), FakeEmbedder())(search_ctx(), "질의", "SKT", None)
        assert e.value.user_message == SEARCH_FAILED


def test_document_search_enforces_timeout_budget(monkeypatch):
    from analysis.retrieval import RetrievalError
    from analysis.sources import SearchDeadlineExceeded

    clock = {"now": 100.0}
    monkeypatch.setattr("analysis.retrieval.time.monotonic", lambda: clock["now"])
    seen_timeouts: dict[str, list[float | None]] = {"embed": [], "call": []}

    class TimedEmbedder:
        def __init__(self, advance: float = 0.0, raise_exc: Exception | None = None):
            self.advance = advance
            self.raise_exc = raise_exc

        def encode(self, embed, texts, *, timeout=None):
            seen_timeouts["embed"].append(timeout)
            clock["now"] += self.advance
            if self.raise_exc is not None:
                raise self.raise_exc
            return [[0.1, 0.2] for _ in texts]

    class TimedClient:
        timeout = 60.0

        def __init__(self, raise_exc: Exception | None = None):
            self.raise_exc = raise_exc

        def call(self, ctx, tool, args, *, timeout=None):
            seen_timeouts["call"].append(timeout)
            if self.raise_exc is not None:
                raise self.raise_exc
            return {"hits": []}

    # 임베딩이 12초를 쓰면 남은 8초만 retrieval call 제한 시간으로 전달된다
    fn = document_search(TimedClient(), TimedEmbedder(advance=12.0))
    assert fn(search_ctx(), "질의", "SKT", None, timeout=20.0) == []
    assert seen_timeouts == {"embed": [20.0], "call": [8.0]}

    # 임베딩이 예산을 모두 쓰면 retrieval call을 부르지 않고 SearchDeadlineExceeded를 던진다
    seen_timeouts["embed"].clear()
    seen_timeouts["call"].clear()
    fn2 = document_search(TimedClient(), TimedEmbedder(advance=25.0))
    with pytest.raises(SearchDeadlineExceeded):
        fn2(search_ctx(), "질의", "SKT", None, timeout=20.0)
    assert seen_timeouts == {"embed": [20.0], "call": []}

    # 예산으로 줄어든 호출이 TimeoutError로 끝나면 PipelineError가 아니라 SearchDeadlineExceeded로 전파된다
    fn3 = document_search(TimedClient(raise_exc=TimeoutError("deadline")), TimedEmbedder())
    with pytest.raises(SearchDeadlineExceeded):
        fn3(search_ctx(), "질의", "SKT", None, timeout=15.0)

    # 예산이 있어도 시간 초과가 아닌 도구 오류는 그대로 PipelineError(SEARCH_FAILED)다
    fn4 = document_search(TimedClient(raise_exc=RetrievalError("EMBED_MISMATCH", {})), TimedEmbedder())
    with pytest.raises(PipelineError) as e:
        fn4(search_ctx(), "질의", "SKT", None, timeout=15.0)
    assert e.value.user_message == SEARCH_FAILED


# ---------- 묶음 검색 ----------


class VectorEmbedder(FakeEmbedder):
    def encode(self, embed, texts):
        self.calls.append((embed, texts))
        return [[float(len(t)), 0.0] for t in texts]


def table_server(log: list[tuple[str, object]], table_error: str | None = None) -> FastMCP:
    """질의 벡터·회사에 따라 다른 조각과 표를 돌려주는 가짜 retrieval."""
    server = FastMCP("fake-batch-retrieval")

    def hits(vec, corp_code):
        n = int(vec[0])
        tables = [f"k41#t{n % 3}", "k41#t9", f"k41#t{n}x", "k41#t-over-limit"]
        return [{**_hit("41", "DART", text=f"조각 {n} {corp_code}"), "table_ids": tables}, _hit("42", "IR", text=f"글 {n}")]

    @server.tool
    def search_documents(query_embedding: list[float], top_k: int = 8, corp_code: str | None = None,
                         period: str | None = None) -> dict:
        log.append(("single", corp_code))
        return {"hits": hits(query_embedding, corp_code), "missing_documents": []}

    @server.tool
    def search_documents_batch(query_embeddings: list[list[float]], top_k: int = 8, corp_code: str | None = None,
                               period: str | None = None) -> dict:
        log.append(("batch", (len(query_embeddings), corp_code)))
        log.append(("period", period))
        return {"results": [hits(v, corp_code) for v in query_embeddings], "missing_documents": []}

    @server.tool
    def get_document_table(table_id: str, max_rows: int | None = None) -> dict:
        log.append(("table", table_id))
        if table_id == "k41#t9" and table_error:
            raise ToolError(json.dumps({"code": table_error, "message": "가짜 오류"}, ensure_ascii=False))
        return {"title": table_id, "rows": [["구분", "2025"], ["투자", "1"]], "row_labels": ["구분", "투자"],
                "cells": [{"r": 1, "c": 1, "col_path": ["2025"], "unit": "백만원", "value": 1.0}]}

    return server


REQUESTS = [("가", "SKT", None), ("나나", "KT", None), ("다다다", "SKT", None), ("가", None, ["42"]),
            ("라라라라", None, None)]


def batch_client(log, table_error=None):
    server = table_server(log, table_error)
    opened: list[dict[str, str]] = []

    def connect(headers):
        opened.append(headers)
        return server

    return RetrievalClient("http://unused/mcp/", "k", connect=connect), opened


def test_search_many_groups_by_company_and_period():
    log: list[tuple[str, object]] = []
    client, _ = batch_client(log)
    requests = [("2026년 1분기 가", "SKT", None), ("2025년 4분기 나", "SKT", None), ("2026년 1분기 다다", "SKT", None),
                ("라", "SKT", None)]
    document_search_many(client, VectorEmbedder())(search_ctx(), requests)
    assert [x for kind, x in log if kind == "batch"] == [(2, "00159023"), (1, "00159023"), (1, "00159023")]
    assert [x for kind, x in log if kind == "period"] == ["2026Q1", "2025Q4", None]


@pytest.mark.parametrize("table_error", [None, "TABLE_NOT_FOUND"])
def test_search_many_matches_one_by_one(table_error):
    single_log, batch_log = [], []
    client, single_opened = batch_client(single_log, table_error)
    one = document_search(client, VectorEmbedder())
    expected = [one(search_ctx(), *r) for r in REQUESTS]

    client, batch_opened = batch_client(batch_log, table_error)
    embedder = VectorEmbedder()
    got = document_search_many(client, embedder)(search_ctx(), REQUESTS)

    assert got == expected and any("표" in c.text for c in got[0])
    assert [texts for _, texts in embedder.calls] == [["가"], ["나나"], ["다다다"], ["라라라라"]]  # 하나씩, 같은 질의는 한 번
    assert [x for kind, x in batch_log if kind == "batch"] == [(2, "00159023"), (1, "00190321"), (1, None), (1, None)]
    assert len(batch_opened) == 4 and len(single_opened) > 4  # 범위마다 검색 1번, 표 1번
    assert batch_opened[2]["X-Scope-Allowed-Document-Keys"] == "42=k42@1"
    assert sum(kind == "table" for kind, _ in batch_log) < sum(kind == "table" for kind, _ in single_log)


def test_search_many_fails_job_on_other_table_error():
    client, _ = batch_client([], "DATA_VERSION_NOT_FOUND")
    with pytest.raises(PipelineError):
        document_search_many(client, VectorEmbedder())(search_ctx(), REQUESTS)


def test_search_many_stops_when_budget_is_gone():
    log: list = []
    client, _ = batch_client(log)
    with pytest.raises(SearchDeadlineExceeded):
        document_search_many(client, VectorEmbedder())(search_ctx(), REQUESTS, timeout=-1.0)
    assert log == []
