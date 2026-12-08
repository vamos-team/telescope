from datetime import date

import pytest

from errors import InvalidQuery
from stores.duckdb.doc_tables import search_document_tables
from tests.conftest import KEYS

AS_OF = date(2026, 12, 31)
SKT = "00159023"


def keys(*ids: str) -> dict[str, str]:
    return {i: KEYS[i] for i in ids}


def test_finds_table_whose_row_has_keyword(cur) -> None:
    got = search_document_tables(cur, SKT, ["무선"], keys("41"), AS_OF)
    assert [t["table_id"] for t in got] == ["ir:skt-2025q4#t3"]
    t = got[0]
    assert (t["document_version_id"], t["doc_type"], t["published_date"], t["cite"]) == (
        "41", "IR", "2026-02-10", "[doc:41]")
    assert t["header"] == ["구분", "2025"]
    assert t["rows"] == [["무선", "1,200"]]  # 낱말이 있는 행만
    assert t["matched"] == 1 and t["section"] == "사업별"


def test_match_ignores_case_and_counts_keywords(cur) -> None:
    got = search_document_tables(cur, SKT, ["ai 데이터", "무선", "없는낱말"], keys("41"), AS_OF)
    assert got[0]["matched"] == 2
    assert got[0]["rows"] == [["AI 데이터센터", "3,500"], ["무선", "1,200"]]


def test_only_allowed_versions_before_as_of(cur) -> None:
    # 44는 기준 시점 뒤 발행, v12-0 표의 버전은 허용 목록에 없다
    assert search_document_tables(cur, SKT, ["구분"], keys("44"), AS_OF) == []
    assert search_document_tables(cur, SKT, ["2023"], keys("41", "44"), AS_OF) == []
    assert search_document_tables(cur, SKT, ["무선"], keys("41"), date(2026, 2, 9)) == []


def test_other_company_and_empty_keys_are_empty(cur) -> None:
    assert search_document_tables(cur, "00190321", ["무선"], keys("41"), AS_OF) == []
    assert search_document_tables(cur, SKT, ["무선"], {}, AS_OF) == []


def test_header_row_alone_does_not_match(cur) -> None:
    # 머리 행에만 있는 낱말은 표 제목 줄이라 행으로 세지 않는다
    assert search_document_tables(cur, SKT, ["구분"], keys("41"), AS_OF) == []


def test_blank_keywords_are_invalid(cur) -> None:
    with pytest.raises(InvalidQuery):
        search_document_tables(cur, SKT, [" ", ""], keys("41"), AS_OF)


def test_limit_and_order(cur) -> None:
    got = search_document_tables(cur, SKT, ["무선", "AI"], keys("41"), AS_OF, limit=1)
    assert len(got) == 1


@pytest.fixture
def rare_cur(tmp_path):
    """흔한 낱말(투자)이 든 표 여러 개와 드문 낱말(앤트로픽·Anthropic)이 든 표."""
    import duckdb

    con = duckdb.connect(str(tmp_path / "rare.duckdb"))
    con.execute("""CREATE SCHEMA doc;
        CREATE TABLE doc.doc_table(table_id VARCHAR, doc_version VARCHAR, doc_type VARCHAR, corp_code VARCHAR,
            period VARCHAR, published_date DATE, section_path VARCHAR[], title VARCHAR, rows VARCHAR[][]);
        CREATE TABLE doc.doc_cell(table_id VARCHAR);""")
    tables = [
        ("d#t1", "d@1", "DART", "2025-08-14", [["법인명", "목적"], ["Astra AI", "일반투자"], ["Anthropic", "일반투자"]]),
        ("ir#v1-1", "ir@1", "IR", "2024-08-06", [["시점", "대상"], ["23.8", "앤트로픽"]]),
    ] + [(f"d#t{i}", "d@1", "DART", "2025-08-14", [["구분", "내용"], ["장기투자자산", "1"]]) for i in range(10, 16)]
    for tid, version, doc_type, published, rows in tables:
        con.execute("INSERT INTO doc.doc_table VALUES (?, ?, ?, '00159023', '2025Q2', ?, ['표'], '', ?)",
                    [tid, version, doc_type, published, rows])
    yield con.cursor()
    con.close()


RARE_KEYS = {"1": "d@1", "2": "ir@1"}


def test_rare_keywords_rank_before_common_ones(rare_cur) -> None:
    got = search_document_tables(rare_cur, SKT, ["앤트로픽", "Anthropic", "투자"], RARE_KEYS, AS_OF, limit=2)
    assert {t["table_id"] for t in got} == {"ir#v1-1", "d#t1"}  # 흔한 낱말만 맞은 표(d#t10~15)보다 앞선다


def test_rows_with_rare_keywords_come_first(rare_cur) -> None:
    got = search_document_tables(rare_cur, SKT, ["Anthropic", "투자"], RARE_KEYS, AS_OF, limit=1)
    assert got[0]["rows"][0] == ["Anthropic", "일반투자"]
