"""공시 표 검색(api-spec 4.1)."""
from datetime import date

import duckdb

from errors import EmbedUnavailable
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


def test_parse_period_takes_out_period_basis_and_whole_statement_words() -> None:
    from stores.duckdb.search import Period, parse_period
    assert parse_period(["23년", "재무제표"]) == (Period(years=frozenset({2023}), whole=True), [])
    assert parse_period(["2023년", "3분기", "영업이익"]) == (Period(frozenset({2023}), frozenset({3})), ["영업이익"])
    assert parse_period(["3Q24", "1q23", "매출"]) == (Period(pairs=frozenset({(2024, 3), (2023, 1)})), ["매출"])
    assert parse_period(["2024년도", "연결기준"]) == (Period(frozenset({2024}), bases=frozenset({"연결"})), [])
    assert parse_period(["FY23", "연결재무제표"]) == (Period(frozenset({2023}), bases=frozenset({"연결"}), whole=True), [])
    assert parse_period(["상반기", "별도", "5G"]) == (Period(quarters=frozenset({2}), bases=frozenset({"별도"})), ["5G"])
    assert parse_period(["10년", "만기", "사채"], known={2025, 2026}) == (Period(), ["10년", "만기", "사채"])
    assert parse_period(["반기재무제표"]) == (Period(quarters=frozenset({2}), whole=True), [])
    assert parse_period(["분기재무제표"]) == (Period(quarters=frozenset({1, 3}), whole=True), [])
    assert parse_period(["2023년재무제표"]) == (Period(frozenset({2023}), whole=True), [])
    assert parse_period(["감사재무제표"]) == (Period(whole=True), ["감사"])     # 모르는 앞부분은 버리지 않는다


def test_company_year_and_whole_statement_word_lists_that_years_tables(cur) -> None:
    """'SKT 25년 재무제표'는 계정 낱말이 없어 SKT의 2025년 기간 표를 모두 돌려준다(#1004)."""
    for q in ("SKT 25년 재무제표", "SKT 2025 재무제표", "SKT 2025년도의 연결 기준 재무제표 보여줘"):
        hits = search_tables(_index(cur), q)
        assert hits and {h["company"] for h in hits} == {"SKT"}
        assert all(h["period"].startswith("2025") and h["hits"] == [] for h in hits)


def test_quarter_and_basis_filter_tables(cur) -> None:
    hits = search_tables(_index(cur), "SKT 3Q25 연결 재무상태표")
    assert hits and all(h["period"] == "2025-09-30" and h["basis"] == "연결" for h in hits)
    assert {h["period"] for h in search_tables(_index(cur), "SKT 3Q25 1Q26 재무제표")} == {"2025-09-30", "2026-03-31"}


def test_row_matching_every_word_comes_first(cur) -> None:
    """'기초 현금'은 두 낱말이 한 행에 같이 있는 '기초 현금및현금성자산'을 '기말 현금…'보다 앞에 둔다."""
    hits = search_tables(_index(cur), "KT 기초 현금")
    first = hits[0]["hits"]
    assert first[0] == {"r": first[0]["r"], "label": "기초 현금및현금성자산", "grp": "", "why": "모든 낱말 일치"}
    assert [h["label"] for h in first].index("기말 현금및현금성자산") > 0


def test_english_role_title_uses_the_companys_korean_title(tmp_path) -> None:
    path = xbrl_fixture.build(tmp_path / "english.duckdb")
    con = duckdb.connect(str(path))
    con.execute("UPDATE role SET definition = '[D210000] Statement of financial position, current/non-current - "
                "Consolidated financial statements' WHERE rcept_no = '20251114000001' AND role_uri LIKE '%D210000'")
    hits = search_tables(TableIndex(con.cursor(), xbrl.same_matches(con.cursor())), "SKT 재무상태표")
    assert "20251114000001:D210000" in {h["tableId"] for h in hits}
    assert {h["title"] for h in hits} == {"재무상태표, 유동/비유동법"}


def test_candidate_names_from_filings_stay_with_their_company(tmp_path) -> None:
    """한 회사가 표준 개념에 붙인 이름표는 다른 회사 행의 후보가 되지 않는다(#1004)."""
    path = xbrl_fixture.build(tmp_path / "corp.duckdb")
    con = duckdb.connect(str(path))
    con.execute("""UPDATE fact_annotation SET candidate_names = ['괴상한이름표'] WHERE rcept_no IN
                   (SELECT rcept_no FROM filing WHERE corp_code = '00159023') AND seq IN
                   (SELECT seq FROM fact_numeric f WHERE f.rcept_no = fact_annotation.rcept_no AND f.concept = 'ifrs-full_Revenue')""")
    index = TableIndex(con.cursor(), xbrl.same_matches(con.cursor()))
    assert {h["company"] for h in search_tables(index, "괴상한이름표")} == {"SKT"}


def test_every_word_hits_put_the_shortest_label_first(cur) -> None:
    """모든 낱말이 맞는 행이 여럿이면 이름이 짧은 행(낱말에 가장 가까운 행)이 먼저다."""
    hits = search_tables(_index(cur), "KT 현금 기말")
    labels = [h["label"] for h in hits[0]["hits"] if h["why"] == "모든 낱말 일치"]
    assert labels == sorted(labels, key=len)


class _Embedder:
    def __init__(self, vector=None, fail=False) -> None:
        self.vector, self.fail, self.calls = vector, fail, []

    def encode(self, embed: str, text: str) -> list[float]:
        self.calls.append((embed, text))
        if self.fail:
            raise EmbedUnavailable("down")
        return self.vector


def _with_vectors(tmp_path, vectors: dict[str, list[float]]):
    path = xbrl_fixture.build(tmp_path / "vectors.duckdb")
    con = duckdb.connect(str(path))
    before = TableIndex(con.cursor(), xbrl.same_matches(con.cursor()))
    con.execute("CREATE TABLE name_vector (name VARCHAR PRIMARY KEY, vector FLOAT[3])")
    con.execute("CREATE TABLE name_vector_model (embed VARCHAR, dim INTEGER, names INTEGER)")
    con.executemany("INSERT INTO name_vector VALUES (?, ?)", list(vectors.items()))
    con.execute("INSERT INTO name_vector_model VALUES ('m@abc', 3, ?)", [len(vectors)])
    return before, TableIndex(con.cursor(), xbrl.same_matches(con.cursor()))


_VECTORS = {"유형자산 및 투자부동산의 취득": [1.0, 0.0, 0.0], "현금및현금성자산": [0.6, 0.8, 0.0], "영업수익": [0.0, 1.0, 0.0]}


def test_meaning_finds_row_with_no_shared_letters(tmp_path) -> None:
    """글자가 겹치지 않는 낱말도 적재 때 만든 이름 벡터로 찾는다(뜻 일치, #1006). 질문 쪽은 판에 적힌 모델로 계정 낱말만 임베딩한다."""
    before, after = _with_vectors(tmp_path, _VECTORS)
    assert after.embed == "m@abc"
    emb = _Embedder([1.0, 0.0, 0.0])
    assert search_tables(before, "KT 기지국 구입", embedder=emb) == [] and emb.calls == []
    hits = search_tables(after, "KT 기지국 구입", embedder=emb)
    assert emb.calls == [("m@abc", "기지국 구입")]
    assert [h["tableId"] for h in hits] == ["20260320000001:D520000"] and hits[0]["score"] == 0
    assert [(h["label"], h["why"]) for h in hits[0]["hits"]] == [
        ("유형자산 및 투자부동산의 취득", "뜻 일치: 유형자산 및 투자부동산의 취득")]   # 0.6은 1위와 0.1 넘게 멀어 뺀다


def test_meaning_hits_come_after_existing_results(tmp_path) -> None:
    """기존 결과(직접 일치·지표 대응·후보 일치)의 표·행·점수는 그대로고, 뜻으로만 찾은 행은 그 뒤에 붙는다."""
    _, after = _with_vectors(tmp_path, _VECTORS)
    for q in ("KT 영업수익", "영업이익", "SKT 매출", "SKT 재무상태표", "현금및현금성자산"):
        old = search_tables(after, q, limit=50)
        new = search_tables(after, q, limit=50, embedder=_Embedder([0.0, 1.0, 0.0]))
        assert [n | {"hits": n["hits"][:len(o["hits"])]} for o, n in zip(old, new)] == old
        assert all(h["why"].startswith("뜻 일치") for o, n in zip(old, new) for h in n["hits"][len(o["hits"]):])
        assert all(n["score"] == 0 for n in new[len(old):])


def test_meaning_is_skipped_when_embedding_fails_or_vectors_are_missing(tmp_path) -> None:
    before, after = _with_vectors(tmp_path, _VECTORS)
    assert search_tables(after, "KT 기지국 구입", embedder=_Embedder(fail=True)) == []
    assert search_tables(after, "KT", embedder=_Embedder([1.0, 0.0, 0.0])) == search_tables(after, "KT")
    assert before.embed is None
    assert search_tables(after, "KT 기지국 구입", embedder=_Embedder([0.3, 0.0, 0.954])) == []   # 하한 0.5 아래
    assert search_tables(after, "KT 기지국 구입", embedder=_Embedder([1.0, 0.0])) == []          # 차원이 다르면 뜻 일치만 뺀다


def test_meaning_rows_come_after_candidate_rows_in_the_same_table(tmp_path) -> None:
    path = xbrl_fixture.build(tmp_path / "both.duckdb")
    con = duckdb.connect(str(path))
    con.execute("UPDATE fact_annotation SET candidate_names = ['자본적지출'] WHERE seq IN "
                "(SELECT seq FROM fact_numeric f WHERE f.rcept_no = fact_annotation.rcept_no AND f.concept = ?)", [_CAPEX])
    con.execute("CREATE TABLE name_vector (name VARCHAR PRIMARY KEY, vector FLOAT[2])")
    con.execute("CREATE TABLE name_vector_model (embed VARCHAR, dim INTEGER, names INTEGER)")
    con.execute("INSERT INTO name_vector VALUES ('기초 현금및현금성자산', [1.0, 0.0])")
    con.execute("INSERT INTO name_vector_model VALUES ('m@abc', 2, 1)")
    index = TableIndex(con.cursor(), xbrl.same_matches(con.cursor()))
    hits = search_tables(index, "KT 자본적지출", embedder=_Embedder([1.0, 0.0]))[0]["hits"]
    assert [h["why"] for h in hits] == ["후보 일치: 자본적지출", "뜻 일치: 기초 현금및현금성자산"]


def test_meaning_gap_is_measured_inside_the_company_and_as_of_scope(tmp_path) -> None:
    """다른 회사·기준 시점 뒤 공시의 더 가까운 이름이 조건 안의 뜻 일치를 밀어내지 않는다."""
    _, alone = _with_vectors(tmp_path, {"유형자산 및 투자부동산의 취득": [0.8, 0.6, 0.0]})
    path = xbrl_fixture.build(tmp_path / "other.duckdb")
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE name_vector (name VARCHAR PRIMARY KEY, vector FLOAT[3])")
    con.execute("CREATE TABLE name_vector_model (embed VARCHAR, dim INTEGER, names INTEGER)")
    con.execute("INSERT INTO name_vector VALUES ('유형자산 및 투자부동산의 취득', [0.8, 0.6, 0.0]), ('매출액', [1.0, 0.0, 0.0])")
    con.execute("INSERT INTO name_vector_model VALUES ('m@abc', 3, 2)")
    both = TableIndex(con.cursor(), xbrl.same_matches(con.cursor()))
    assert any(x.table["company"] == "SKT" and x.label == "매출액" for x in both.rows)
    want = search_tables(alone, "KT 기지국 구입", embedder=_Embedder([1.0, 0.0, 0.0]))
    assert want and search_tables(both, "KT 기지국 구입", embedder=_Embedder([1.0, 0.0, 0.0])) == want
