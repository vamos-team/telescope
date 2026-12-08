from collections import Counter
from dataclasses import replace
from datetime import date

from job_shell.jobs.pipeline import DataVersionScope, JobContext

from analysis.sources import CardSkipped, Chunk
from card_plan.gather import DOC_SEARCH_UNAVAILABLE, TABLES_UNAVAILABLE, CardPlanSources, SearchUnavailable, gather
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
    # 현금흐름은 분기 값이 계산값이다(반기 누적 − 1분기 누적). 그 분기 공시의 누적 행을 표 카드로 쓴다
    {"quarter": "2025Q2", "account": "investing_cf", "value": 50, "cite": None, "rcept_date": "2025-08-14",
     "rcept_no": "A2", "derived": {"op": "subtract", "inputs": [
         {"value": -300, "rcept_no": "A2", "cite": "[A2:D520000#r9c0]", "role": "ytd_q2"},
         {"value": -350, "rcept_no": "A1", "cite": "[A1:D520000#r9c0]", "role": "ytd_q1"}]}},
]
QUARTERS = ["2024Q1", "2024Q2", "2024Q3", "2024Q4", "2025Q1", "2025Q2"]


def _spec(kind, empty=False):
    pt = {"value": None if empty else 1.0, "published_date": "2025-08-14", "cites": []}
    return {"kind": kind, "title": f"{kind} 차트", "series": [{"name": "s", "points": [pt]}]}


def fake_sources(*, empty_kind=None, news_calls=None, calls=None, all_empty=False, search_calls=None, table_calls=None,
                 tables_down=False, search_down=False):
    calls = calls if calls is not None else Counter()

    def financials(ctx, args):
        calls["financials"] += 1
        calls["max_quarters"] = args.get("max_quarters")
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
        if search_down:
            raise SearchUnavailable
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

    def tables(ctx, args):
        calls["tables"] += 1
        if table_calls is not None:
            table_calls.append(args)
        if tables_down:
            return {"tables": [], "unavailable": True}
        if all_empty:
            return {"tables": []}
        hit = lambda v, pub: {"table_id": f"t-{v}", "document_version_id": v, "doc_type": "DART", "period": "2025Q2",
                              "published_date": pub, "section": "3. 타법인출자 현황(상세)", "title": "", "matched": 1,
                              "header": ["법인명", "지분율"], "rows": [["Anthropic", "0.7"]], "cite": f"[doc:{v}]"}
        return {"tables": [hit("89", "2025-08-14"), hit("77", "2025-08-14")]}  # 77은 허용 목록 밖

    return CardPlanSources(financials=financials, chart=chart, search=search, news=news, tables=tables)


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


def test_same_article_for_several_companies_is_one_candidate():
    calls = []
    cands, _ = gather(CTX, PAYLOAD, interp(companies=["SKT", "KT"], keywords=["해킹"]), "p",
                      fake_sources(news_calls=calls))
    assert len(calls) == 2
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


def _docs(cands):
    return [c for c in cands if c.kind == "doc"]


def test_keyword_table_docs_come_first_with_matched_row():
    calls = []
    cands, warnings = gather(CTX, PAYLOAD, interp(keywords=["Anthropic", "앤트로픽"]), "p", fake_sources(table_calls=calls))
    docs = _docs(cands)
    assert docs[0].fields == {"documentId": "31"}
    assert "타법인출자 현황" in docs[0].title
    # 일치한 행을 먼저 쓴다(머리 행이 길면 요약 300자 안에서 행이 잘리기 때문)
    assert docs[0].snippet.index("Anthropic") < docs[0].snippet.index("법인명")
    # 같은 공시가 기간 문서로 또 나오지 않는다. 허용 목록 밖 문서(77)는 버린다
    assert [c.fields["documentId"] for c in docs].count("31") == 1
    assert calls == [{"corp_code": "00159023", "keywords": ["Anthropic", "앤트로픽"], "limit": 5}]
    assert TABLES_UNAVAILABLE not in warnings


def test_no_keywords_skips_table_search():
    calls = Counter()
    gather(CTX, PAYLOAD, interp(keywords=[]), "p", fake_sources(calls=calls))
    assert calls["tables"] == 0


def test_table_search_failure_is_a_warning():
    cands, warnings = gather(CTX, PAYLOAD, interp(keywords=["Anthropic"]), "p", fake_sources(tables_down=True))
    assert TABLES_UNAVAILABLE in warnings
    assert _docs(cands)  # 기간 문서는 그대로 낸다


def test_document_search_failure_keeps_other_candidates():
    cands, warnings = gather(CTX, PAYLOAD, interp(accounts=["op_income"], keywords=["Anthropic"]), "p",
                             fake_sources(search_down=True))
    assert DOC_SEARCH_UNAVAILABLE in warnings
    kinds = {c.kind for c in cands}
    assert {"table", "dash", "doc"} <= kinds
    assert warnings.count(DOC_SEARCH_UNAVAILABLE) == 1


def test_table_docs_do_not_need_embedding():
    no_embed = replace(CTX, data_version=DataVersionScope(id=1, duckdb_path="x", embed=None))
    cands, _ = gather(no_embed, PAYLOAD, interp(keywords=["Anthropic"]), "p", fake_sources())
    assert _docs(cands)[0].fields == {"documentId": "31"}


def test_derived_quarter_uses_own_filing_cumulative_row():
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["investing_cf"]), "p", fake_sources())
    tables = [c for c in cands if c.kind == "table"]
    assert [(c.fields["tableId"], c.fields["rows"], c.period) for c in tables] == [("A2:D520000", [9], "2025Q2")]
    assert "누적" in tables[0].snippet  # 카드에 보이는 공시 값(그 공시의 누적 칸)


def test_default_period_does_not_warn_about_unpublished_quarter():
    from card_plan.interpret import confirm

    raw = interp(periods=[], accounts=["op_income"])
    defaulted = confirm(raw, date(2025, 9, 30), ["op_income"])
    assert defaulted.periods == ["2025Q3"]
    cands, warns = gather(CTX, PAYLOAD, defaulted, "p", fake_sources())
    assert _tables(cands)  # 공시된 최신 분기로 찾는다
    assert not [w for w in warns if "아직 공시되지 않아" in w]


def test_table_doc_without_section_has_clean_title():
    def tables(ctx, args):
        return {"tables": [{"table_id": "ir#v1", "document_version_id": "88", "doc_type": "IR", "period": "2025Q2",
                            "published_date": "2025-08-07", "section": "", "title": "", "matched": 1,
                            "header": ["기간", "투자"], "rows": [["23.8", "앤트로픽"]], "cite": "[doc:88]"}]}
    cands, _ = gather(CTX, PAYLOAD, interp(keywords=["앤트로픽"]), "p", replace(fake_sources(), tables=tables))
    doc = _docs(cands)[0]
    assert doc.title == "SKT IR 자료 2025Q2"
    assert doc.snippet.startswith("23.8 | 앤트로픽")


def _event_tables(period, published="2024-05-14"):
    def tables(ctx, args):
        return {"tables": [{"table_id": "t", "document_version_id": "89", "doc_type": "DART", "period": period,
                            "published_date": published, "section": "타법인출자 현황", "title": "", "matched": 1,
                            "header": ["법인명"], "rows": [["Anthropic"]], "cite": "[doc:89]"}]}
    return tables


def _defaulted(**kw):
    from card_plan.interpret import confirm

    return confirm(interp(periods=[], **kw), date(2025, 9, 30), ["op_income", "investing_cf"])


def test_event_quarter_from_keyword_tables_adds_tables_of_that_quarter():
    cands, _ = gather(CTX, PAYLOAD, _defaulted(accounts=["op_income"], keywords=["Anthropic"]), "p",
                      replace(fake_sources(), tables=_event_tables("2024Q1")))
    tables = [c for c in cands if c.kind == "table"]
    assert ("B1:D320000", "2024Q1") in _tables(cands)       # 사건 시기 표
    assert ("A2:D320000", "2025Q2") in _tables(cands)       # 공시된 최신 분기 표는 그대로
    event = next(c for c in tables if c.period == "2024Q1")
    assert "사건 시기" in event.title


def test_event_quarter_is_not_used_when_sentence_has_period():
    cands, _ = gather(CTX, PAYLOAD, interp(periods=["2025Q2"], accounts=["op_income"], keywords=["Anthropic"]), "p",
                      replace(fake_sources(), tables=_event_tables("2024Q1")))
    assert ("B1:D320000", "2024Q1") not in _tables(cands)


def test_old_event_quarter_widens_financials_window_up_to_limit():
    calls = Counter()
    gather(CTX, PAYLOAD, _defaulted(accounts=["op_income"], keywords=["Anthropic"]), "p",
           replace(fake_sources(calls=calls), tables=_event_tables("2021Q4", "2022-03-16")))
    assert calls["max_quarters"] == 16  # 2021Q4 ~ 2025Q3
    calls = Counter()
    gather(CTX, PAYLOAD, _defaulted(accounts=["op_income"], keywords=["Anthropic"]), "p",
           replace(fake_sources(calls=calls), tables=_event_tables("2010Q1", "2010-05-14")))
    assert calls["max_quarters"] == 40


def test_table_candidate_reads_like_statement_with_eok_values():
    def financials(ctx, args):
        return {"quarters": QUARTERS, "rows": [
            _row("2025Q2", "op_income", "[A2:D320000#r4c0]", value=537_000_000_000),
            _row("2025Q2", "total_assets", "[A2:D210000#r9c0]", value=29_304_310_000_000),
            {"quarter": "2025Q2", "account": "investing_cf", "value": 50, "cite": None, "rcept_date": "2025-08-14",
             "rcept_no": "A2", "derived": {"op": "subtract", "inputs": [
                 {"value": -331_799_000_000, "rcept_no": "A2", "cite": "[A2:D520000#r9c0]", "role": "ytd_q2"}]}}]}
    cands, _ = gather(CTX, PAYLOAD, interp(accounts=["op_income", "total_assets", "investing_cf"]), "p",
                      replace(fake_sources(), financials=financials))
    by_id = {c.fields["tableId"]: c for c in cands if c.kind == "table"}
    assert by_id["A2:D320000"].title == "SKT 2025Q2 손익계산서"
    assert by_id["A2:D320000"].snippet == "영업이익 2025Q2 5,370억원"
    assert by_id["A2:D210000"].title == "SKT 2025Q2 재무상태표"
    assert by_id["A2:D210000"].snippet == "자산총계 2025Q2 293,043억원"
    assert by_id["A2:D520000"].title == "SKT 2025Q2 현금흐름표"
    assert by_id["A2:D520000"].snippet == "투자활동 현금흐름 2025Q2(누적) -3,318억원"


def test_every_account_has_korean_name():
    from card_plan.gather import ACCOUNT_NAMES
    from card_plan.pipeline import ACCOUNTS

    assert set(ACCOUNTS) <= set(ACCOUNT_NAMES)
