"""카드 구성 도구 묶음(#615): 허용 문서 목록, 패널 목록, 조회 기록, 결과 자르기."""

import json

from card_plan.models import Interpretation
from card_plan.tools import MAX_RESULT_CHARS, CORP_CODES, Toolbox, _clip
from tests.card_plan_fakes import ALLOWED, ARTICLE, CTX, IS_TABLE, FakeRetrieval

SKT = Interpretation(companies=["SKT"], periods=["2025Q3"], accounts=[], keywords=[], query="q", about="none")
KT = Interpretation(companies=["KT"], periods=["2025Q3"], accounts=[], keywords=[], query="q", about="none")


def _run(box: Toolbox, name: str, **args):
    return json.loads(box.run(name, json.dumps(args, ensure_ascii=False)))


def test_list_documents_comes_from_payload_and_filters():
    box = Toolbox(CTX, {"allowed_documents": ALLOWED}, FakeRetrieval(), SKT)
    docs = _run(box, "list_documents")["documents"]
    assert [d["document_id"] for d in docs] == ["31", "30"]  # 최근 발행 순
    assert docs[1]["title"] == "SKT IR 자료 2025Q3" and docs[1]["kind"] == "IR"
    assert [d["document_id"] for d in _run(box, "list_documents", company="SKT")["documents"]] == ["30"]
    # 목록만 본 문서는 내용을 읽은 것이 아니다
    assert box.ledger.docs == set()


def test_document_is_recorded_only_when_content_found():
    box = Toolbox(CTX, {"allowed_documents": ALLOWED}, FakeRetrieval(), SKT)
    _run(box, "find_in_document", document_version_id="89", keywords=["해킹"])
    assert box.ledger.docs == set()
    _run(box, "find_in_document", document_version_id="88", keywords=["해킹"])
    assert box.ledger.docs == {"30"}


def test_filing_table_is_recorded_with_shape_and_trimmed():
    box = Toolbox(CTX, {"allowed_documents": []}, FakeRetrieval(), SKT)
    got = _run(box, "get_filing_table", table_id=IS_TABLE)
    seen = box.ledger.tables[IS_TABLE]
    assert (seen.company, seen.n_rows, seen.n_cols, str(seen.rcept_date)) == ("SKT", 6, 2, "2025-11-14")
    assert "concept" not in got["rows"][0] and got["rows"][0]["values"] == [1.0, 1.0]
    assert box.tool_counts == {"get_filing_table": 1}
    assert box.tool_seconds["get_filing_table"] >= 0


def test_company_panels_only_for_skt():
    skt = Toolbox(CTX, {}, FakeRetrieval(), SKT)
    assert "pl_op" in {p["panel"] for p in _run(skt, "list_dashboard_panels")["panels"]}
    kt = Toolbox(CTX, {}, FakeRetrieval(), KT)
    assert {p["panel"] for p in _run(kt, "list_dashboard_panels")["panels"]} == {"peer_opm"}
    assert kt.ledger.panels == {"peer_opm"}


def test_company_names_become_corp_codes():
    retrieval = FakeRetrieval()
    box = Toolbox(CTX, {}, retrieval, SKT)
    _run(box, "query_financials", company="KT", accounts=["op_income"])
    assert retrieval.calls[-1] == ("query_financials", {"corp_code": CORP_CODES["KT"], "accounts": ["op_income"],
                                                        "basis": "consolidated", "cumulative": False, "compact": True})


def test_search_documents_only_with_search_function():
    assert "search_documents" not in {s["function"]["name"] for s in Toolbox(CTX, {"allowed_documents": ALLOWED},
                                                                             FakeRetrieval(), SKT).specs()}
    box = Toolbox(CTX, {"allowed_documents": ALLOWED}, FakeRetrieval(), SKT, search=lambda *a: [])
    assert "search_documents" in {s["function"]["name"] for s in box.specs()}


def test_long_results_are_clipped():
    text = _clip({"x": "가" * (MAX_RESULT_CHARS * 2)})
    assert len(text) < MAX_RESULT_CHARS + 100 and text.endswith("다시 부르세요)")


def test_news_articles_are_recorded_with_company_and_date():
    box = Toolbox(CTX, {}, FakeRetrieval(), SKT)
    _run(box, "search_news", company="SKT", keywords=["해킹"])
    seen = box.ledger.news[ARTICLE]
    assert (seen.company, str(seen.published_date)) == ("SKT", "2025-05-02")


# ---- 네이버 뉴스 검색(search_news_live, #765) ----

def _names(box: Toolbox) -> set[str]:
    return {s["function"]["name"] for s in box.specs()}


def test_live_search_is_off_by_default_and_needs_data_version():
    from dataclasses import replace

    assert "search_news_live" not in _names(Toolbox(CTX, {}, FakeRetrieval(), SKT))
    assert "search_news_live" in _names(Toolbox(CTX, {}, FakeRetrieval(), SKT, live_news=True))
    no_version = replace(CTX, data_version=None)
    assert "search_news_live" not in _names(Toolbox(no_version, {}, FakeRetrieval(), SKT, live_news=True))
    off = _run(Toolbox(CTX, {}, FakeRetrieval(), SKT), "search_news_live", company="SKT", query="SKT 해킹")
    assert off["error"] == "UNKNOWN_TOOL"


def test_live_articles_are_recorded_with_item_but_llm_sees_no_item():
    from tests.card_plan_fakes import LIVE_ARTICLE, LIVE_ITEM

    fake = FakeRetrieval()
    box = Toolbox(CTX, {}, fake, SKT, live_news=True)
    out = _run(box, "search_news_live", company="SKT", query="SKT 해킹")
    assert fake.calls[-1] == ("search_news_live", {"corp_code": CORP_CODES["SKT"], "query": "SKT 해킹", "sort": "sim",
                                                   "limit": 10})
    assert [a["article_id"] for a in out["articles"]] == [LIVE_ARTICLE, ARTICLE]   # 원본이 빈 기사는 뺀다
    assert all("item" not in a for a in out["articles"]) and out["live_calls_left"] == 1
    seen = box.ledger.live[LIVE_ARTICLE]
    assert (seen.company, str(seen.published_date), seen.item) == ("SKT", "2025-04-22", LIVE_ITEM)
    assert "bbbbbbbbbbbbbbbb" not in box.ledger.live


def test_live_search_is_capped_per_job_and_bad_arguments_do_not_count():
    fake = FakeRetrieval()
    box = Toolbox(CTX, {}, fake, SKT, live_news=True)
    assert _run(box, "search_news_live", company="삼성", query="x")["error"] == "BAD_ARGUMENTS"
    _run(box, "search_news_live", company="SKT", query="SKT 해킹")
    _run(box, "search_news_live", company="SKT", query="SK텔레콤 유심 유출", sort="date")
    third = _run(box, "search_news_live", company="SKT", query="SKT 침해")
    assert third["error"] == "LIVE_SEARCH_LIMIT"
    assert [t for t, _ in fake.calls].count("search_news_live") == 2 and box.ledger.live_calls == 2


def test_live_search_failure_is_returned_and_counted():
    from analysis.retrieval import RetrievalError

    class Down(FakeRetrieval):
        def call(self, ctx, tool, args, **kw):
            if tool == "search_news_live":
                raise RetrievalError("NEWS_LIVE_UNAVAILABLE", {"code": "NEWS_LIVE_UNAVAILABLE", "message": "실패", "status": 502})
            return super().call(ctx, tool, args, **kw)

    box = Toolbox(CTX, {}, Down(), SKT, live_news=True)
    out = _run(box, "search_news_live", company="SKT", query="SKT 해킹")
    assert out["error"] == "NEWS_LIVE_UNAVAILABLE" and box.ledger.live_calls == 1 and not box.ledger.live
