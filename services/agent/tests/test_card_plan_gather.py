from collections import Counter
from dataclasses import replace
from datetime import date

from job_shell.jobs.pipeline import DataVersionScope, JobContext

from analysis.sources import CardSkipped, Chunk
from card_plan.gather import CardPlanSources, gather
from card_plan.models import Interpretation

CTX = JobContext(job_id="j", as_of_date=date(2025, 9, 30), allowed_document_version_ids=frozenset({"88", "89", "90"}),
                 data_version=DataVersionScope(id=1, duckdb_path="x", embed="m@c"),
                 allowed_document_keys={"88": "ir:00159023:2025Q2@1", "89": "dart:20250814001526@2", "90": "ir:00190321:2025Q2@3"})


def _doc(doc_id, version, key, company, published):
    return {"document_id": doc_id, "document_version_id": version, "doc_version": key, "company": company,
            "published_date": published, "role": "EVIDENCE"}


PAYLOAD = {"allowed_documents": [
    _doc("30", "88", "ir:00159023:2025Q2@1", "SKT", "2025-08-07"),
    _doc("31", "89", "dart:20250814001526@2", "SKT", "2025-08-14"),
    _doc("32", "90", "ir:00190321:2025Q2@3", "KT", "2025-08-08"),
]}


def interp(**kw) -> Interpretation:
    base = {"companies": ["SKT"], "periods": ["2025Q2"], "accounts": [], "keywords": [], "query": "q"}
    return Interpretation(**(base | kw))


def _row(quarter, account, cite, value=100, rcept="2025-08-14"):
    return {"quarter": quarter, "account": account, "value": value, "cite": cite, "rcept_date": rcept}


ROWS = [
    _row("2025Q2", "op_income", "[A2:D320000#r4c0]"), _row("2025Q2", "revenue", "[A2:D320000#r0c0]"),
    _row("2025Q1", "op_income", "[A1:D320000#r4c0]", rcept="2025-05-14"),
    _row("2024Q3", "op_income", "[B3:D320000#r4c0]", rcept="2024-11-14"),
    _row("2024Q2", "op_income", "[B2:D320000#r4c0]", rcept="2024-08-14"),
    _row("2024Q1", "op_income", "[B1:D320000#r4c0]", rcept="2024-05-14"),
    _row("2025Q2", "op_income", None),  # 계산한 값(cite 없음)
]
QUARTERS = ["2024Q1", "2024Q2", "2024Q3", "2024Q4", "2025Q1", "2025Q2"]


def _spec(kind, empty=False):
    pt = {"value": None if empty else 1.0, "published_date": "2025-08-14", "cites": []}
    return {"kind": kind, "title": f"{kind} 차트", "series": [{"name": "s", "points": [pt]}]}


def fake_sources(*, empty_kind=None, news_calls=None, calls=None, all_empty=False, search_calls=None):
    calls = calls if calls is not None else Counter()

    def financials(ctx, args):
        calls["financials"] += 1
        if all_empty:
            return {"quarters": [], "rows": []}
        return {"quarters": QUARTERS, "rows": [r for r in ROWS if r["account"] in args["accounts"]]}

    def chart(ctx, args):
        calls["chart"] += 1
        if all_empty or args["kind"] == empty_kind:
            return _spec(args["kind"], empty=True)
        return _spec(args["kind"])

    def search(ctx, query, company, versions):
        calls["search"] += 1
        if search_calls is not None:
            search_calls.append(versions)
        if all_empty:
            return []
        mk = lambda v, c, t="해킹 대응 비용": Chunk(document_version_id=v, title=f"문서 {v}", source="IR", company=c,
                                                 text=t, published_date=date(2025, 8, 7))
        if versions is not None:  # 기간 문서 안에서만 찾기
            return [mk(v, "SKT", f"{v} 해당 분기 설명") for v in versions if v == "88"]
        return [mk("88", "SKT"), mk("99", "SKT"), mk("90", "KT")]

    def news(ctx, args):
        calls["news"] += 1
        if news_calls is not None:
            news_calls.append(args)
        if all_empty:
            return {"articles": []}
        return {"articles": [{"article_id": "a1", "title": "SKT 해킹", "publisher": "언론", "published_date": "2025-05-02",
                              "description": "유심", "cite": "[news:a1]"}]}

    return CardPlanSources(financials=financials, chart=chart, search=search, news=news)


def _tables(cands):
    return [(c.fields["tableId"], c.period) for c in cands if c.kind == "table"]


def test_tables_merge_rows_of_same_table():
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income", "revenue"]), "p", fake_sources())
    t1 = next(c for c in cands if c.kind == "table")
    assert (t1.id, t1.fields, t1.period) == ("t1", {"tableId": "A2:D320000", "rows": [0, 4], "cols": [0]}, "2025Q2")
    assert t1.company == "SKT" and t1.published_date == date(2025, 8, 14)


def test_quarter_keeps_asked_and_prior_year_only():
    cands, warns = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "p", fake_sources())
    assert _tables(cands) == [("A2:D320000", "2025Q2"), ("B2:D320000", "2024Q2")] and warns == []


def test_year_period_uses_published_quarters():
    cands, _ = gather(CTX, PAYLOAD, interp(periods=["2025"], accounts=["op_income"]), "p", fake_sources())
    assert _tables(cands) == [("A2:D320000", "2025Q2"), ("A1:D320000", "2025Q1"),
                              ("B2:D320000", "2024Q2"), ("B1:D320000", "2024Q1")]


def test_unpublished_quarter_falls_back_to_latest_with_warning():
    cands, warns = gather(CTX, PAYLOAD, interp(periods=["2025Q3"], accounts=["op_income"]), "p", fake_sources())
    assert _tables(cands) == [("A2:D320000", "2025Q2"), ("B2:D320000", "2024Q2")]
    assert "2025Q3 실적은 기준 시점에 아직 공시되지 않아 2025Q2 자료를 씁니다." in warns


def test_charts_use_mvp_panels_for_skt():
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "p", fake_sources())
    assert [c.fields["panel"] for c in cands if c.kind == "dash"] == ["plq_op", "plq_opm"]


def test_annual_panels_for_past_year():
    cands, _ = gather(CTX, PAYLOAD, interp(periods=["2024"], accounts=["op_income", "capex"]), "p", fake_sources())
    assert [c.fields["panel"] for c in cands if c.kind == "dash"] == ["pl_op", "pl_opm", "capex", "capex_ratio"]


def test_chart_without_data_is_dropped():
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "p", fake_sources(empty_kind="perf_combo"))
    assert not [c for c in cands if c.kind == "dash"]


def test_chart_skipped_by_source_is_dropped():
    def chart(ctx, args):
        raise CardSkipped("없음")

    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "p", replace(fake_sources(), chart=chart))
    assert not [c for c in cands if c.kind == "dash"]


def test_peer_chart_only_with_peer_word_and_for_any_company():
    no = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "SKT 영업이익 감소", fake_sources())[0]
    yes = gather(CTX, PAYLOAD, interp(companies=["KT"], accounts=["op_income"]), "3사 중 KT 영업이익", fake_sources())[0]
    assert "peer_opm" not in [c.fields.get("panel") for c in no]
    assert [c.fields.get("panel") for c in yes if c.kind == "dash"] == ["peer_opm"]


def test_no_company_panels_for_non_skt():
    cands, _ = gather(CTX, PAYLOAD, interp(companies=["KT"], accounts=["op_income"]), "p", fake_sources())
    assert not [c for c in cands if c.kind == "dash"]


def test_period_documents_come_first_with_scoped_snippet():
    calls = []
    cands, _ = gather(CTX, PAYLOAD, interp(), "p", fake_sources(search_calls=calls))
    docs = [c for c in cands if c.kind == "doc"]
    assert [c.fields for c in docs] == [{"documentId": "30"}, {"documentId": "31"}]  # KT IR·허용 밖 문서는 없음
    assert docs[0].snippet.startswith("88 해당 분기 설명") and calls[0] == ["88", "89"]


def test_period_documents_fall_back_to_latest_published():
    cands, _ = gather(CTX, PAYLOAD, interp(periods=["2025Q3"]), "p", fake_sources())
    assert [c.fields for c in cands if c.kind == "doc"][:2] == [{"documentId": "30"}, {"documentId": "31"}]


def test_news_candidates_and_date_from():
    calls = []
    cands, _ = gather(CTX, PAYLOAD, interp(keywords=["해킹"]), "p", fake_sources(news_calls=calls))
    assert calls[0]["date_from"] == "2025-01-01" and calls[0]["keywords"] == ["해킹"]
    assert calls[0]["corp_code"] == "00159023"
    assert [c.fields for c in cands if c.kind == "news"] == [{"articleId": "a1"}]


def test_no_news_call_without_keywords():
    calls = Counter()
    gather(CTX, PAYLOAD, interp(), "p", fake_sources(calls=calls))
    assert calls["news"] == 0


def test_no_data_version_skips_db_candidates_with_warning():
    cands, warns = gather(replace(CTX, data_version=None), {"allowed_documents": []},
                          interp(accounts=["op_income"], keywords=["해킹"]), "p", fake_sources())
    assert cands == []
    assert "활성 데이터 판이 없어 공시 표·시각화·뉴스를 찾지 않았습니다." in warns
    assert "문서 검색 모델이 없어 문서를 찾지 않았습니다." in warns


def test_empty_results_do_not_widen_search():
    calls = Counter()
    cands, _ = gather(CTX, {"allowed_documents": []}, interp(accounts=["op_income"], keywords=["해킹"]), "p",
                      fake_sources(all_empty=True, calls=calls))
    assert cands == [] and (calls["financials"], calls["search"], calls["news"]) == (1, 1, 1)


def test_empty_query_skips_document_search():
    calls = Counter()
    gather(CTX, {"allowed_documents": []}, interp(query=" ", keywords=[]), "p", fake_sources(calls=calls))
    assert calls["search"] == 0


def test_news_unavailable_is_warning_not_failure():
    cands, warns = gather(CTX, PAYLOAD, interp(keywords=["해킹"]), "p",
                          replace(fake_sources(), news=lambda ctx, args: {"articles": [], "unavailable": True}))
    assert not [c for c in cands if c.kind == "news"]
    assert "뉴스를 조회하지 못해 뉴스 없이 골랐습니다." in warns
