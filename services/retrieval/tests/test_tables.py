"""공시 표 조회(api-spec 4.2)."""
import pytest

from errors import TableGone, TableNotFound
from stores.duckdb.tables import get_table
from tests.conftest import VERSION


def test_income_statement_rows_columns_and_fields(cur) -> None:
    t = get_table(cur, "20251114000001:D320000")
    assert t["company"] == "SKT" and t["basis"] == "연결" and t["unit"] == "원"
    assert t["title"] == "손익계산서, 성격별 분류"
    assert (t["rceptDate"], t["reportCode"], t["period"]) == ("2025-11-14", "11014", "2025-09-30")
    assert t["cols"] == ["당기 3개월", "당기 누적", "전기 3개월", "전기 누적"]
    assert t["colPeriods"][0] == {"type": "duration", "start": "2025-07-01", "end": "2025-09-30"}
    assert [r["label"] for r in t["rows"]] == ["영업수익", "영업이익(손실)"]  # 값이 없는 행(매출액)은 뺀다
    rev = t["rows"][0]
    assert rev["values"] == [4300, 12700, 4000, 12000]
    assert rev["acodes"] == ["ifrs-full_Revenue"] * 4
    assert (rev["depth"], rev["grp"]) == (0, "")
    assert t["dataset"] == {"version": "xbrl-1.0/ingest-1.3", "loadedAt": "2026-11-30T19:00:00"}
    assert t["supersededBy"] is None and t["raw"] == [] and t["noteNo"] is None


def test_company_concept_gets_standard_concept_and_parent(cur) -> None:
    child = get_table(cur, "20260318000001:D320000")["rows"][1]
    assert child["conceptId"] == "entity00159023_RevenueOfRevenue"
    assert child["stdConceptId"] == "ifrs-full_Revenue"
    assert (child["depth"], child["grp"], child["path"]) == (1, "영업수익", "영업수익")


def test_separate_table_reads_separate_facts_only(cur) -> None:
    t = get_table(cur, "20260318000001:D320005")
    assert t["basis"] == "별도"
    assert t["rows"][0]["values"] == [12000, 11000]


def test_balance_sheet_column_names(cur) -> None:
    t = get_table(cur, "20251114000001:D210000")
    assert t["cols"] == ["당기말", "전기말"]
    assert t["rows"][-1]["values"] == [29500, 29000]


def test_same_concept_as_opening_and_closing_rows(cur) -> None:
    """현금흐름표의 기초·기말 현금은 같은 개념이지만 두 행이고, 기초는 시작 전날 잔액을 읽는다."""
    t = get_table(cur, "20260320000001:D520000")
    rows = {r["label"]: r for r in t["rows"]}
    assert rows["기초 현금및현금성자산"]["values"] == [800]
    assert rows["기말 현금및현금성자산"]["values"] == [900]
    assert rows["기초 현금및현금성자산"]["conceptId"] == rows["기말 현금및현금성자산"]["conceptId"]
    assert [r["r"] for r in t["rows"]] == list(range(len(t["rows"])))


def test_row_order_is_stable_across_calls(cur) -> None:
    a = get_table(cur, "20260318000001:D320000")
    b = get_table(cur, "20260318000001:D320000")
    assert [r["conceptId"] for r in a["rows"]] == [r["conceptId"] for r in b["rows"]]


@pytest.mark.parametrize("table_id", [
    "20260318000001:D999990",    # 없는 role
    "29990101000001:D320000",    # 없는 공시
    "20260318000001:D610000",    # 범위 밖(자본변동표)
    "not-a-table-id",
])
def test_not_found(cur, table_id: str) -> None:
    with pytest.raises(TableNotFound):
        get_table(cur, table_id)


def test_replaced_filing_is_gone_with_superseded_by(cur) -> None:
    with pytest.raises(TableGone) as e:
        get_table(cur, "20260514000009:D320000")
    assert e.value.extra["supersededBy"] == "20260515000001:D320000"


def test_superseded_by_is_none_when_new_filing_has_no_such_table(cur) -> None:
    with pytest.raises(TableGone) as e:
        get_table(cur, "20260514000009:D520000")
    assert e.value.extra["supersededBy"] is None


def test_replacement_after_as_of_is_not_shown(cur) -> None:
    from datetime import date
    with pytest.raises(TableNotFound):
        get_table(cur, "20260514000009:D320000", as_of=date(2026, 3, 31))


def test_as_of_hides_later_filing(cur) -> None:
    from datetime import date
    with pytest.raises(TableNotFound):
        get_table(cur, "20260515000001:D320000", as_of=date(2026, 3, 31))


def test_http_table_endpoint(api) -> None:
    res = api.post("/internal/v1/filings/tables/20260318000001:D320000", json={"dataVersion": VERSION})
    assert res.status_code == 200
    body = res.json()
    assert body["tableId"] == "20260318000001:D320000"
    assert body["dataset"]["dataVersionId"] == 1


def test_http_errors_have_code(api) -> None:
    gone = api.post("/internal/v1/filings/tables/20260514000009:D320000", json={"dataVersion": VERSION})
    assert gone.status_code == 410
    assert gone.json() == {"code": "TABLE_GONE", "message": "정정공시로 바뀐 표입니다.",
                           "tableId": "20260514000009:D320000", "supersededBy": "20260515000001:D320000"}
    missing = api.post("/internal/v1/filings/tables/29990101000001:D320000", json={"dataVersion": VERSION})
    assert (missing.status_code, missing.json()["code"]) == (404, "TABLE_NOT_FOUND")


def test_http_requires_data_version_and_key(api) -> None:
    assert api.post("/internal/v1/filings/tables/20260318000001:D320000", json={}).status_code == 422
    bad = api.post("/internal/v1/filings/tables/20260318000001:D320000",
                   json={"dataVersion": {"id": 1, "duckdbPath": "../x.duckdb"}})
    assert (bad.status_code, bad.json()["code"]) == (422, "INVALID_DATA_VERSION")
    api.headers.pop("X-Internal-Api-Key")
    assert api.post("/internal/v1/filings/tables/20260318000001:D320000",
                    json={"dataVersion": VERSION}).status_code == 401


# ---- 주석 표(차원 있는 표, #305) ----
NOTE = "20260318000001:D822100"
PPE = "ifrs-full_PropertyPlantAndEquipment"
CLASS = "ifrs-full_ClassesOfPropertyPlantAndEquipmentAxis"
CARRY = "ifrs-full_CarryingAmountAccumulatedDepreciationAmortisationAndImpairmentAndGrossCarryingAmountAxis"
DEP = "ifrs-full_DepreciationPropertyPlantAndEquipment"


def _rows(t, key):
    return [r for r in t["rows"] if r["rowKey"] == key]


def test_note_table_identity_and_columns(cur) -> None:
    t = get_table(cur, NOTE)
    assert (t["title"], t["noteNo"], t["basis"], t["unit"]) == ("유형자산", "12", "연결", "원")
    # 당기 변동(기간)과 함께, 기간 열로 읽히지 않는 전기말 잔액은 시점 열로 더한다
    assert t["cols"] == ["당기", "전기말"]
    assert set(t["rows"][0]) >= {"r", "label", "path", "grp", "depth", "values", "conceptId", "stdConceptId",
                                 "rowKey", "negated"}


def test_note_rows_expand_members_in_definition_order(cur) -> None:
    """행 = 계정 × 멤버. 표시 구조 순서 → 멤버 순서(정의 구조, 없으면 라벨순). 합계(기본) 멤버뿐인 행이 먼저."""
    t = get_table(cur, NOTE)
    first = [(r["rowKey"].replace("ifrs-full_", ""), r["label"]) for r in t["rows"][:9]]
    assert first == [
        ("PropertyPlantAndEquipment", "유형자산 합계"),
        (f"PropertyPlantAndEquipment|{CARRY[10:]}=GrossCarryingAmountMember", "총장부금액 > 유형자산 합계"),
        (f"PropertyPlantAndEquipment|{CARRY[10:]}=AccumulatedDepreciationAndAmortisationMember",
         "감가상각누계액 > 유형자산 합계"),
        (f"PropertyPlantAndEquipment|{CLASS[10:]}=LandMember", "토지 > 유형자산 합계"),           # 표시 구조는 건물이 먼저
        (f"PropertyPlantAndEquipment|{CLASS[10:]}=BuildingsMember", "건물 > 유형자산 합계"),
        # 축 2개: 식별자는 축 이름순, 이름은 하위 표의 축 순서로 잇는다
        (f"PropertyPlantAndEquipment|{CARRY[10:]}=GrossCarryingAmountMember|{CLASS[10:]}=BuildingsMember",
         "건물 > 총장부금액 > 유형자산 합계"),
        (f"PropertyPlantAndEquipment|{CARRY[10:]}=AccumulatedDepreciationAndAmortisationMember|"
         f"{CLASS[10:]}=BuildingsMember", "건물 > 감가상각누계액 > 유형자산 합계"),
        (f"PropertyPlantAndEquipment|{CLASS[10:]}=entity00159023_AEquipmentMember", "가설비 > 유형자산 합계"),
        (f"PropertyPlantAndEquipment|{CLASS[10:]}=entity00159023_BEquipmentMember", "나설비 > 유형자산 합계"),
    ]
    assert t["rows"][0]["path"] == "유형자산의 장부금액에 대한 공시 [표]" and t["rows"][0]["depth"] == 1


def test_note_total_row_and_scope(cur) -> None:
    """합계 멤버를 적어 둔 사실은 합계 행과 같은 자리(앞 값), 별도(SeparateMember) 값은 연결 표에 들어오지 않는다."""
    t = get_table(cur, NOTE)
    assert t["rows"][0]["values"] == [1000, 900]
    land = _rows(t, f"{PPE}|{CLASS}=ifrs-full_LandMember")
    assert [(r["label"], r["values"][0]) for r in land] == [    # 별도 999는 들어오지 않는다
        ("토지 > 유형자산 합계", 250), ("토지 > 기초 유형자산", 225), ("토지 > 기말 유형자산", 250)]
    assert all(999 not in r["values"] for r in t["rows"])


def test_note_same_concept_with_other_labels_stays_separate(cur) -> None:
    t = get_table(cur, NOTE)
    assert [r["label"] for r in _rows(t, PPE)] == ["유형자산 합계", "기초 유형자산", "기말 유형자산"]
    opening = _rows(t, PPE)[1]
    assert opening["values"][0] == 900                      # 기초는 기간 시작 전날 잔액


def test_note_negated_rows_keep_original_values(cur) -> None:
    t = get_table(cur, NOTE)
    dep = _rows(t, DEP) + _rows(t, f"{DEP}|{CLASS}=ifrs-full_BuildingsMember")
    assert [(r["label"], r["negated"], r["values"][0]) for r in dep] == [
        ("감가상각비", True, 200), ("건물 > 감가상각비", True, 150)]
    assert not any(r["negated"] for r in t["rows"] if r["conceptId"] != DEP)


def test_note_row_order_is_stable(cur) -> None:
    a, b = get_table(cur, NOTE), get_table(cur, NOTE)
    assert [r["rowKey"] for r in a["rows"]] == [r["rowKey"] for r in b["rows"]]


def test_statement_rows_have_row_key_and_negated(cur) -> None:
    t = get_table(cur, "20260320000001:D520000")
    assert [(r["rowKey"], r["negated"]) for r in t["rows"]][-2:] == [
        ("ifrs-full_CashAndCashEquivalents", False), ("ifrs-full_CashAndCashEquivalents", False)]
    assert all(r["rowKey"] == r["conceptId"] for r in t["rows"])


def test_note_correction_and_as_of_work_like_statements(cur) -> None:
    from datetime import date
    with pytest.raises(TableGone) as e:
        get_table(cur, "20260514000009:D822100")
    assert e.value.extra["supersededBy"] == "20260515000001:D822100"
    with pytest.raises(TableNotFound):
        get_table(cur, "20260515000001:D822100", as_of=date(2026, 3, 31))
    q1 = get_table(cur, "20260515000001:D822100", as_of=date(2026, 5, 15))
    assert q1["cols"][0] == "당기" and q1["rows"][0]["values"][0] == 2000


@pytest.mark.parametrize("table_id", [
    "20260318000001:D822100a",   # 정의 구조만 있는 하위 묶음
    "20260318000001:D822105",    # 없는 role(별도 주석)
    "20260318000001:U801300a",   # 회사 주석의 정의 구조만 있는 하위 묶음
    "20260318000001:U801305",    # 없는 회사 주석
    "20260318000001:X801300",    # D · U 말고 다른 글자
])
def test_note_not_found(cur, table_id: str) -> None:
    with pytest.raises(TableNotFound):
        get_table(cur, table_id)


def test_note_tables_are_not_in_search_index(cur) -> None:
    from stores.duckdb import xbrl
    from stores.duckdb.search import TableIndex
    index = TableIndex(cur, xbrl.same_matches(cur))
    assert not any(":D8" in x.table["tableId"] or ":U8" in x.table["tableId"] for x in index.rows)


def test_company_note_table(cur) -> None:
    """회사가 만든 주석(U8)도 표준 주석과 같은 방법으로 만든다. role 주소가 회사 고유번호로 시작해도 코드만 본다."""
    t = get_table(cur, "20260318000001:U801300")
    assert (t["tableId"], t["title"], t["noteNo"], t["basis"]) == ("20260318000001:U801300", "선급비용", "7", "연결")
    assert t["cols"] == ["당기말", "전기말"]
    assert [(r["label"], r["rowKey"], r["values"]) for r in t["rows"]] == [
        ("유동 선급비용", "ifrs-full_CurrentPrepaidExpenses", [120, 110])]


def test_http_note_table(api) -> None:
    res = api.post(f"/internal/v1/filings/tables/{NOTE}", json={"dataVersion": VERSION})
    assert res.status_code == 200
    row = res.json()["rows"][0]
    assert row["rowKey"] == PPE and row["negated"] is False


def test_find_note_tables_by_number_and_basis(cur) -> None:
    """번호가 맞는 주석 표는 모두(번호순, 같으면 코드순): 같은 번호, 나뉜 묶음('12' → '12-1'), 번호가 여럿인 묶음('18, 19').
    값이 없는 글 주석은 빼고, 연결/별도가 다르면 없다."""
    from datetime import date

    from stores.duckdb.tables import find_note_tables
    assert find_note_tables(cur, "20260318000001", "12", "consolidated") == [
        {"tableId": "20260318000001:D822100", "title": "유형자산", "noteNo": "12", "basis": "연결", "source": "xbrl"},
        {"tableId": "20260318000001:U801500", "title": "유형자산 - 담보", "noteNo": "12", "basis": "연결", "source": "xbrl"},
        {"tableId": "20260318000001:U801800", "title": "유형자산 - 재평가", "noteNo": "12-1", "basis": "연결", "source": "xbrl"},
        {"tableId": "20260318000001:U801700", "title": "유형자산 - 손상", "noteNo": "12-2", "basis": "연결", "source": "xbrl"}]
    ids = lambda no: [t["tableId"].split(":")[1] for t in find_note_tables(cur, "20260318000001", no, "consolidated")]
    assert ids("12-1") == ["U801800"]
    assert ids("12-2") == ["U801700"]
    assert ids("12-3") == [] and ids("1") == []          # 나뉜 번호끼리, '1'과 '12'는 서로 걸리지 않는다
    assert ids("18") == ids("19") == ["U801900"]

    assert [t["tableId"] for t in find_note_tables(cur, "20260318000001", "7", "consolidated")] == [
        "20260318000001:U801300"]
    assert find_note_tables(cur, "20260318000001", "12", "separate") == []
    assert find_note_tables(cur, "20260318000001", "99", "consolidated") == []
    assert find_note_tables(cur, "29990101000001", "12", "consolidated") == []      # 없는 공시
    assert find_note_tables(cur, "20260515000001", "12", "consolidated", as_of=date(2026, 5, 14)) == []
    assert [t["tableId"] for t in find_note_tables(cur, "20260515000001", "12", "consolidated",
                                                   as_of=date(2026, 5, 15))] == ["20260515000001:D822100"]



def test_find_note_tables_falls_back_to_doc_tables(cur) -> None:
    """XBRL 주석이 없는 공시는 원문 주석 표를 같은 키로 찾는다(#425). 번호순, 같으면 표 번호순.
    번호는 note_matches로 비교해 '17, 18'은 17로도 18로도, '12'는 '12-1'도 찾는다. 출처는 source='doc'."""
    from stores.duckdb.tables import find_note_tables
    assert find_note_tables(cur, "20251114000001", "12", "consolidated") == [
        {"tableId": "dart:20251114000001#t12", "title": "주석 12 표", "noteNo": "12", "basis": "연결",
         "source": "doc", "origin": "code"},
        {"tableId": "dart:20251114000001#t40", "title": "주석 12 표", "noteNo": "12", "basis": "연결",
         "source": "doc", "origin": "code"},
        {"tableId": "dart:20251114000001#t41", "title": "주석 12-1 표", "noteNo": "12-1", "basis": "연결",
         "source": "doc", "origin": "code"}]
    ids = lambda no, basis="consolidated", **kw: [t["tableId"].split("#")[1]
                                                  for t in find_note_tables(cur, "20251114000001", no, basis, **kw)]
    assert ids("12-1") == ["t41"]
    assert ids("12", "separate") == ["t42"]
    assert ids("17") == ids("18") == ["t50"]               # 제목 하나에 두 주석
    assert ids("1") == [] and ids("99") == []
    assert [(t["origin"], t["source"]) for t in find_note_tables(cur, "20251114000001", "2", "consolidated")] == [
        ("vlm", "doc")]


def test_doc_note_tables_follow_as_of_and_do_not_mix_with_xbrl(cur) -> None:
    """기준 시점: published_date <= 기준일만 본다. 접수번호를 정한 조회라 정정본이 나온 뒤(valid_to 이후)에도
    그 접수번호의 표를 준다. XBRL 주석이 있는 공시는 원문 표를 섞지 않는다."""
    from datetime import date

    from stores.duckdb.tables import find_note_tables
    ids = lambda rcept, as_of=None: [t["tableId"] for t in find_note_tables(cur, rcept, "9", "consolidated", as_of=as_of)]
    assert ids("20220316000250") == ["dart:20220316000250#t9", "dart:20220316000250#t10"]   # XBRL도 filing도 없는 공시
    assert ids("20220316000250", date(2022, 3, 15)) == []
    assert ids("20220316000250", date(2022, 4, 30)) == ["dart:20220316000250#t9", "dart:20220316000250#t10"]
    assert ids("20220316000250", date(2022, 5, 1)) == ["dart:20220316000250#t9", "dart:20220316000250#t10"]
    assert ids("20220316000250", date(2026, 1, 1)) == ["dart:20220316000250#t9", "dart:20220316000250#t10"]
    assert find_note_tables(cur, "20251114000001", "12", "consolidated", as_of=date(2025, 11, 13)) == []
    assert all(t["source"] == "xbrl" for t in find_note_tables(cur, "20260318000001", "12", "consolidated"))
    assert find_note_tables(cur, "20260318000001", "13", "consolidated") == []      # 원문에만 있는 번호도 섞지 않는다


def test_doc_note_tables_without_note_columns() -> None:
    """note_no · note_basis 열이 없는 예전 판은 오류 없이 빈 목록."""
    import duckdb

    from stores.duckdb.doc_tables import find_note_doc_tables
    con = duckdb.connect()
    con.execute("CREATE SCHEMA doc; CREATE TABLE doc.doc_table(table_id VARCHAR, rcept_no VARCHAR)")
    assert find_note_doc_tables(con.cursor(), "20251114000001", "12", "consolidated") == []
    con.execute("DROP TABLE doc.doc_table")
    assert find_note_doc_tables(con.cursor(), "20251114000001", "12", "consolidated") == []


def test_http_note_tables(api) -> None:
    res = api.post("/internal/v1/filings/notes",
                   json={"dataVersion": VERSION, "rceptNo": "20260318000001", "noteNo": "12", "basis": "연결"})
    assert res.status_code == 200
    body = res.json()
    assert [t["tableId"] for t in body["data"]] == ["20260318000001:D822100", "20260318000001:U801500",
                                                    "20260318000001:U801800", "20260318000001:U801700"]
    assert body["dataset"]["dataVersionId"]
    empty = api.post("/internal/v1/filings/notes",
                     json={"dataVersion": VERSION, "rceptNo": "20260318000001", "noteNo": "12", "basis": "별도"})
    assert empty.status_code == 200 and empty.json()["data"] == []


@pytest.mark.parametrize("change", [
    {"rceptNo": "2026031800000"},          # 13자리
    {"noteNo": "12."},
    {"noteNo": ""},
    {"basis": "consolidated"},             # 표 응답과 같은 한국어 값만
    {"basis": None},
])
def test_http_note_tables_rejects_bad_input(api, change) -> None:
    body = {"dataVersion": VERSION, "rceptNo": "20260318000001", "noteNo": "12", "basis": "연결", **change}
    assert api.post("/internal/v1/filings/notes", json=body).status_code == 422


@pytest.mark.parametrize("definition, expected", [
    ("[D822100] 12. 유형자산 | …", ("12", "유형자산")),
    ("[D822300] 15-1 차입금_사채 | …", ("15-1", "차입금_사채")),
    ("[D822400] 19-1. 담보 | …", ("19-1", "담보")),
    ("[U801900] 18, 19 사채 및 차입금 | …", ("18, 19", "사채 및 차입금")),
    ("[U801900] 18 및 19. 사채 | …", ("18, 19", "사채")),
    ("[D836500] 특수관계자거래 | …", (None, "특수관계자거래")),
])
def test_note_title(definition, expected) -> None:
    from stores.duckdb import xbrl
    assert xbrl.note_title(definition) == expected
