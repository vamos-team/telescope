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
