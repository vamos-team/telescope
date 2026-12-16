"""공시 표 검색(api-spec 4.1)."""
from datetime import date

import duckdb

from stores.duckdb import xbrl
from stores.duckdb.search import TableIndex, parse_question, search_tables
from stores.duckdb.tables import build_tables, filings, load_statements
from tests import xbrl_fixture
from tests.conftest import VERSION


def test_parse_question_splits_companies_and_words() -> None:
    assert parse_question("SKT와 LG U+ 영업이익 추이는?") == (["SKT", "LGU+"], ["영업이익"])
    assert parse_question("kt 감가 비교") == (["KT"], ["감가"])
    assert parse_question("SK브로드밴드와 SKT 영업이익") == (["SK브로드밴드", "SKT"], ["영업이익"])


def _index(cur) -> TableIndex:
    return TableIndex(cur, xbrl.same_matches(cur))


def test_direct_label_match_groups_rows_by_table(cur) -> None:
    hits = search_tables(_index(cur), "영업이익")
    assert hits and all(h["hits"][0]["label"] == "영업이익(손실)" for h in hits)
    first = hits[0]
    assert set(first) == {"tableId", "company", "title", "basis", "period", "unit", "score", "hits"}
    assert first["hits"][0]["why"] == "직접 일치"


def test_concept_dictionary_expands_alias(cur) -> None:
    hits = search_tables(_index(cur), "SKT 매출")      # '매출'은 지표 rev의 별칭 → 표준 개념 Revenue 행
    rows = {(h["tableId"], x["label"], x["why"]) for h in hits for x in h["hits"]}
    assert ("20260318000001:D320000", "영업수익", "대응: 매출(영업수익)") in rows
    assert all(h["company"] == "SKT" for h in hits)


def test_company_filter_and_as_of(cur) -> None:
    assert {h["company"] for h in search_tables(_index(cur), "KT 영업수익")} == {"KT"}
    before = search_tables(_index(cur), "영업수익", as_of=date(2026, 3, 31))
    assert "20260515000001:D320000" not in {h["tableId"] for h in before}


def test_http_search_endpoint(api) -> None:
    res = api.post("/internal/v1/filings/search", json={"dataVersion": VERSION, "q": "자산총계"})
    assert res.status_code == 200
    body = res.json()
    assert body["data"][0]["hits"][0]["label"] == "자산총계"
    assert api.post("/internal/v1/filings/search", json={"dataVersion": VERSION, "q": ""}).status_code == 422


def test_alias_match_is_not_too_wide() -> None:
    from stores.duckdb.search import _matching_metrics
    ids = lambda w: sorted(m.id for m in _matching_metrics(w))  # noqa: E731
    assert ids("유형자산감가상각비") == ["ppeDep"]          # '자산'·'감가상각비'·'유형자산'에 걸리지 않는다
    assert ids("유동자산") == ["curA"]
    assert ids("현금흐름") == ["cff", "cfi", "cfo"]
    assert ids("영업이익률") == ["op"]
    assert ids("매출") == ["rev"]


def test_company_filter_applies_before_cutting_candidates(cur) -> None:
    """다른 회사 행이 많아 상위 후보를 다 차지해도 고른 회사 표가 나온다."""
    index = _index(cur)
    kt = [i for i, x in enumerate(index.rows) if x.table["company"] == "KT"]
    others = [x for x in index.rows if x.table["company"] != "KT"]
    index.rows = others * 40 + [index.rows[i] for i in kt]     # KT 행을 맨 뒤로, 다른 회사 행을 잔뜩
    hits = search_tables(index, "KT 영업수익")
    assert hits and {h["company"] for h in hits} == {"KT"}


def test_statements_loaded_at_once_build_the_same_tables(cur) -> None:
    """한 번에 읽어 만든 표는 공시마다 읽어 만든 표와 같다(#402)."""
    same = xbrl.same_matches(cur)
    loaded = load_statements(cur)
    built = [(build_tables(cur, f, same=same), build_tables(cur, f, same=same, loaded=loaded)) for f in filings(cur)]
    assert any(one for one, _ in built)
    assert all(one == at_once for one, at_once in built)


def test_index_without_statements_is_empty() -> None:
    con = duckdb.connect()
    con.execute(xbrl_fixture.SCHEMA)
    assert search_tables(TableIndex(con.cursor(), {}), "매출") == []


def test_company_only_returns_that_companys_tables_newest_first(cur) -> None:
    """회사명만 입력하면 그 회사 표를 모두 최근 공시부터 돌려준다. 맞은 행이 없어 hits는 비어 있다."""
    index = _index(cur)
    skt = search_tables(index, "SKT")
    assert len(skt) == 7 and {h["company"] for h in skt} == {"SKT"}
    assert [h["tableId"].split(":")[0] for h in skt] == sorted((h["tableId"].split(":")[0] for h in skt), reverse=True)
    assert all(h["hits"] == [] for h in skt)
    assert [h["tableId"] for h in search_tables(index, "SK텔레콤")] == [h["tableId"] for h in skt]
    assert {h["company"] for h in search_tables(index, "KT")} == {"KT"} and len(search_tables(index, "KT")) == 2


def test_company_only_respects_as_of(cur) -> None:
    hits = search_tables(_index(cur), "SKT", as_of=date(2026, 3, 31))
    assert hits and "20260515000001:D210000" not in {h["tableId"] for h in hits}


def test_table_title_match(cur) -> None:
    hits = search_tables(_index(cur), "SKT 재무상태표")
    assert [h["tableId"] for h in hits] == ["20260515000001:D210000", "20260318000001:D210000",
                                            "20251114000001:D210000"]


def test_company_with_account_word_is_unchanged(cur) -> None:
    """계정 이름 검색은 그대로다. 표 이름 검색이 끼어들지 않는다."""
    hits = search_tables(_index(cur), "SKT 매출")
    assert len(hits) == 4 and all(h["hits"] for h in hits)


_CAPEX = "entity00190321_AcquisitionOfIntangibleAssetAndInvestmentPropertyOfCashFlowsFromUsedInInvestingActivities"


def _with_candidates(tmp_path, names: list[str]):
    path = xbrl_fixture.build(tmp_path / "candidates.duckdb")
    con = duckdb.connect(str(path))
    before = TableIndex(con.cursor(), xbrl.same_matches(con.cursor()))
    con.execute("UPDATE fact_annotation SET candidate_names = ? WHERE seq IN "
                "(SELECT seq FROM fact_numeric f WHERE f.rcept_no = fact_annotation.rcept_no AND f.concept = ?)",
                [names, _CAPEX])
    con.execute("INSERT INTO concept_match VALUES (?, 'same', 'shown_vote', "
                "'ifrs-full_PurchaseOfPropertyPlantAndEquipment', '설비투자 지출', 3, NULL, NULL)", [_CAPEX])
    con.execute("INSERT INTO concept_match VALUES (?, 'narrower', 'parent', "
                "'ifrs-full_CashFlowsFromUsedInInvestingActivities', '투자활동현금흐름', NULL, NULL, NULL)", [_CAPEX])
    con.execute("INSERT INTO concept_match VALUES (?, 'candidate', 'shown_vote_rank', "
                "'ifrs-full_PurchaseOfIntangibleAssets', '시설투자 현금유출', 2, NULL, NULL)", [_CAPEX])
    return before, TableIndex(con.cursor(), xbrl.same_matches(con.cursor()))


def test_candidate_name_finds_row_the_label_misses(tmp_path) -> None:
    """행 이름에 없는 낱말도 적재기가 붙인 후보 계정명(candidate_names · concept_match same·candidate)으로 찾는다(#984, #985)."""
    before, after = _with_candidates(tmp_path, ["자본적지출"])
    assert search_tables(before, "KT 자본적지출") == []
    for q, name in (("KT 자본적지출", "자본적지출"), ("설비투자", "설비투자 지출"), ("시설투자", "시설투자 현금유출")):
        hits = search_tables(after, q)
        assert [h["tableId"] for h in hits] == ["20260320000001:D520000"]
        assert hits[0]["score"] == 0
        assert hits[0]["hits"] == [{"r": hits[0]["hits"][0]["r"], "label": "유형자산 및 투자부동산의 취득",
                                    "grp": "", "why": f"후보 일치: {name}"}]
    assert search_tables(after, "투자활동현금흐름") == []       # narrower(하위 내역)는 후보로 쓰지 않는다


def test_candidate_hits_come_after_existing_results(tmp_path) -> None:
    """기존 두 방법으로 찾은 표·행의 순서와 점수는 그대로고, 후보로만 찾은 행은 그 뒤에 붙는다."""
    before, after = _with_candidates(tmp_path, ["영업수익", "현금및현금성자산"])
    for q in ("KT 영업수익", "영업수익", "현금및현금성자산", "영업이익", "SKT 매출", "SKT 재무상태표", "SKT", "KT"):
        old, new = search_tables(before, q, limit=50), search_tables(after, q, limit=50)
        assert [n | {"hits": n["hits"][:len(o["hits"])]} for o, n in zip(old, new)] == old
        assert all(h["why"].startswith("후보 일치") for o, n in zip(old, new) for h in n["hits"][len(o["hits"]):])
        assert all(n["score"] == 0 for n in new[len(old):])
    kt = search_tables(after, "KT 영업수익")
    assert kt[-1]["hits"][-1]["why"] == "후보 일치: 영업수익"
