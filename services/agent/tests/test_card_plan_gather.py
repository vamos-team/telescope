from collections import Counter
from dataclasses import replace
from datetime import date

from job_shell.jobs.pipeline import DataVersionScope, JobContext

from analysis.sources import CardSkipped, Chunk
from card_plan.gather import CardPlanSources, gather
from card_plan.models import Interpretation

CTX = JobContext(job_id="j", as_of_date=date(2025, 9, 30), allowed_document_version_ids=frozenset({"88"}),
                 data_version=DataVersionScope(id=1, duckdb_path="x", embed="m@c"), allowed_document_keys={"88": "ir:x@1"})
PAYLOAD = {"allowed_documents": [{"document_id": "30", "document_version_id": "88"}]}


def interp(**kw) -> Interpretation:
    base = {"companies": ["SKT"], "periods": ["2025Q3"], "accounts": [], "keywords": [], "query": "q"}
    return Interpretation(**(base | kw))


def _row(quarter, account, cite, value=100, rcept="2025-11-14"):
    return {"quarter": quarter, "account": account, "value": value, "cite": cite, "rcept_date": rcept}


def _spec(kind, empty=False):
    pt = {"value": None if empty else 1.0, "published_date": "2025-11-14", "cites": []}
    return {"kind": kind, "title": f"{kind} 차트", "series": [{"name": "s", "points": [pt]}]}


def fake_sources(*, empty_kind=None, extra_quarter=None, news_calls=None, calls=None, all_empty=False):
    calls = calls if calls is not None else Counter()

    def financials(ctx, args):
        calls["financials"] += 1
        if all_empty:
            return {"rows": []}
        rows = [_row("2025Q3", "op_income", "[A:D320000#r4c0]"), _row("2025Q3", "revenue", "[A:D320000#r0c0]"),
                _row("2024Q3", "op_income", "[B:D320000#r4c0]", rcept="2024-11-14"),
                _row("2025Q3", "op_income", None)]  # 계산한 값(cite 없음)
        if extra_quarter:
            rows.append(_row(extra_quarter, "op_income", "[Z:D320000#r4c0]", rcept="2025-08-14"))
        return {"rows": [r for r in rows if r["account"] in args["accounts"]]}

    def chart(ctx, args):
        calls["chart"] += 1
        if all_empty or args["kind"] == empty_kind:
            return _spec(args["kind"], empty=True)
        return _spec(args["kind"])

    def search(ctx, query, company, versions):
        calls["search"] += 1
        if all_empty:
            return []
        mk = lambda v, c: Chunk(document_version_id=v, title=f"문서 {v}", source="IR", company=c, text="해킹 대응 비용",
                                published_date=date(2025, 8, 7))
        return [mk("88", "SKT"), mk("99", "SKT"), mk("88", "KT")]

    def news(ctx, args):
        calls["news"] += 1
        if news_calls is not None:
            news_calls.append(args)
        if all_empty:
            return {"articles": []}
        return {"articles": [{"article_id": "a1", "title": "SKT 해킹", "publisher": "언론", "published_date": "2025-05-02",
                              "description": "유심", "cite": "[news:a1]"}]}

    return CardPlanSources(financials=financials, chart=chart, search=search, news=news)


def test_tables_merge_rows_of_same_table():
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income", "revenue"]), "p", fake_sources())
    tables = [c for c in cands if c.kind == "table"]
    assert [(c.id, c.fields, c.period) for c in tables] == [
        ("t1", {"tableId": "A:D320000", "rows": [0, 4], "cols": [0]}, "2025Q3"),
        ("t2", {"tableId": "B:D320000", "rows": [4], "cols": [0]}, "2024Q3")]
    assert tables[0].company == "SKT" and tables[0].published_date == date(2025, 11, 14)


def test_tables_keep_only_asked_period_and_prior_year():
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "p", fake_sources(extra_quarter="2025Q2"))
    assert {c.period for c in cands if c.kind == "table"} == {"2025Q3", "2024Q3"}


def test_charts_follow_preset_map_and_skip_empty():
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "p", fake_sources(empty_kind="growth_rev_op"))
    assert [c.fields["panel"] for c in cands if c.kind == "dash"] == ["v2:perf_combo:SKT:q:consolidated:eok"]


def test_chart_skipped_by_source_is_dropped():
    src = fake_sources()

    def chart(ctx, args):
        raise CardSkipped("없음")

    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "p", replace(src, chart=chart))
    assert not [c for c in cands if c.kind == "dash"]


def test_peer_chart_only_with_peer_word():
    no = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "SKT 영업이익 감소", fake_sources())[0]
    yes = gather(CTX, PAYLOAD, interp(accounts=["op_income"]), "3사 중 SKT 영업이익 감소", fake_sources())[0]
    assert not any("peer_opm" in c.fields.get("panel", "") for c in no)
    assert any(c.fields.get("panel") == "v2:peer_opm:SKT:y:consolidated:eok" for c in yes)


def test_no_chart_for_skb():
    cands, _ = gather(CTX, PAYLOAD, interp(companies=["SKB"], accounts=["op_income"]), "p", fake_sources())
    assert not [c for c in cands if c.kind == "dash"]


def test_docs_map_version_to_document_id_and_drop_unknown_or_other_company():
    cands, _ = gather(CTX, PAYLOAD, interp(), "p", fake_sources())
    assert [c.fields for c in cands if c.kind == "doc"] == [{"documentId": "30"}]


def test_news_candidates_and_date_from():
    calls = []
    cands, _ = gather(CTX, PAYLOAD, interp(keywords=["해킹"]), "p", fake_sources(news_calls=calls))
    assert calls[0]["date_from"] == "2025-04-01" and calls[0]["keywords"] == ["해킹"]
    assert calls[0]["corp_code"] == "00159023"
    assert [c.fields for c in cands if c.kind == "news"] == [{"articleId": "a1"}]


def test_no_news_call_without_keywords():
    calls = Counter()
    gather(CTX, PAYLOAD, interp(), "p", fake_sources(calls=calls))
    assert calls["news"] == 0


def test_no_data_version_skips_db_candidates_with_warning():
    cands, warns = gather(replace(CTX, data_version=None), PAYLOAD, interp(accounts=["op_income"], keywords=["해킹"]),
                          "p", fake_sources())
    assert cands == []
    assert "활성 데이터 판이 없어 공시 표·시각화·뉴스를 찾지 않았습니다." in warns
    assert "문서 검색 모델이 없어 문서를 찾지 않았습니다." in warns


def test_empty_results_do_not_widen_search():
    calls = Counter()
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income"], keywords=["해킹"]), "p",
                      fake_sources(all_empty=True, calls=calls))
    assert cands == [] and (calls["financials"], calls["search"], calls["news"]) == (1, 1, 1)


def test_empty_query_skips_document_search():
    calls = Counter()
    gather(CTX, PAYLOAD, interp(query=" ", keywords=[]), "p", fake_sources(calls=calls))
    assert calls["search"] == 0


def test_news_unavailable_is_warning_not_failure():
    src = fake_sources()
    cands, warns = gather(CTX, PAYLOAD, interp(keywords=["해킹"]), "p",
                          replace(src, news=lambda ctx, args: {"articles": [], "unavailable": True}))
    assert not [c for c in cands if c.kind == "news"]
    assert "뉴스를 조회하지 못해 뉴스 없이 골랐습니다." in warns
