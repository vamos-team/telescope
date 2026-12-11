"""판의 대상 회사 표(#904)로 회사를 읽는다. 표가 없는 예전 판이면 고정 목록과 같다(지금 동작 그대로)."""
import shutil
from datetime import date
from pathlib import Path

import duckdb
import pytest

from errors import InvalidQuery
from stores.companies import Companies, Target
from stores.duckdb import news
from stores.duckdb.metrics import query_metrics
from stores.duckdb.search import parse_question
from tests.conftest import FIXTURE

SAMSUNG = Target("00126380", "삼성전자", "삼성전자", "005930")
SEED = [Target("00159023", "SKT", "SK텔레콤", "017670"), Target("00190321", "KT", "KT", "030200"),
        Target("00231363", "LGU+", "LG유플러스", "032640"), Target("00243988", "SKB", "SK브로드밴드", None)]


@pytest.fixture
def with_targets(data_root: Path, tmp_path: Path):
    """테스트 판에 대상 회사 표를 더한 사본(SKT·KT·삼성전자). 예전 판(표 없음) 테스트와 섞이지 않게 사본에 쓴다."""
    path = tmp_path / "with-targets.duckdb"
    shutil.copyfile(data_root / FIXTURE, path)
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA IF NOT EXISTS market")
    con.execute("CREATE TABLE market.target_company (corp_code VARCHAR PRIMARY KEY, short_name VARCHAR NOT NULL,"
                " name VARCHAR NOT NULL, stock_code VARCHAR, news_queries VARCHAR[] NOT NULL, position INTEGER NOT NULL)")
    con.executemany("INSERT INTO market.target_company VALUES (?, ?, ?, ?, ?, ?)",
                    [("00159023", "SKT", "SK텔레콤", "017670", ["SK텔레콤"], 0),
                     ("00190321", "KT", "KT", "030200", ["KT"], 1),
                     ("00126380", "삼성전자", "삼성전자", "005930", ["삼성전자"], 2)])
    yield con.cursor()
    con.close()


def test_old_version_without_table_uses_the_fixed_list(cur) -> None:
    co = Companies.of(cur)
    assert co.targets == []
    assert co.default_names() == ["SKT", "KT", "LGU+", "SK브로드밴드"]
    assert co.display_name("00243988") == "SK브로드밴드" and co.screen_name("00243988") == "SKB"
    assert co.extra_words() == {}


def test_table_is_read_in_order(with_targets) -> None:
    co = Companies.of(with_targets)
    assert [t.corp_code for t in co.targets] == ["00159023", "00190321", "00126380"]
    assert co.default_names() == ["SKT", "KT", "삼성전자"]


def test_current_four_keep_their_old_labels_and_new_companies_use_the_short_name() -> None:
    co = Companies([*SEED, SAMSUNG])
    # 지금 4곳은 표가 있어도 예전 표기(재무 SK브로드밴드, 뉴스 SKB)
    assert co.display_name("00243988") == "SK브로드밴드"
    assert co.screen_name("00243988") == "SKB"
    assert co.display_name("00126380") == co.screen_name("00126380") == "삼성전자"
    assert co.display_name("99999999") == "99999999"


def test_code_of_accepts_names_and_codes_from_both_lists() -> None:
    co = Companies([*SEED, SAMSUNG])
    assert co.code_of("SK브로드밴드") == co.code_of("00243988") == "00243988"
    assert co.code_of("삼성전자") == co.code_of("00126380") == "00126380"
    assert co.screen_code_of("SKB") == "00243988"
    assert co.code_of("없는회사") is None


def test_extra_words_only_add_companies_outside_the_fixed_list() -> None:
    co = Companies([*SEED, SAMSUNG])
    assert co.extra_words() == {"삼성전자": "삼성전자"}
    assert co.extra_words(screen=True) == {"삼성전자": "삼성전자"}


def test_metrics_default_companies_follow_the_table(with_targets) -> None:
    result = query_metrics(with_targets, metrics=["rev"])
    companies = {v["company"] for v in result["values"]} | {m["company"] for m in result["missing"]}
    assert companies == {"SKT", "KT", "삼성전자"}


def test_metrics_accept_a_company_only_in_the_table(with_targets, cur) -> None:
    # 표에 있는 회사는 알 수 없는 회사 오류 없이 조회된다(이 판에 그 회사 공시가 없어 값은 없다)
    result = query_metrics(with_targets, companies=["삼성전자"], metrics=["rev"])
    assert result["values"] == []
    with pytest.raises(InvalidQuery):
        query_metrics(cur, companies=["삼성전자"], metrics=["rev"])  # 표 없는 예전 판은 지금처럼 모르는 회사


def test_question_and_news_query_find_a_company_only_in_the_table() -> None:
    extra = Companies([*SEED, SAMSUNG]).extra_words()
    assert parse_question("삼성전자 매출", extra) == (["삼성전자"], ["매출"])
    assert parse_question("삼성전자 매출") == ([], ["삼성전자", "매출"])  # 고정 목록만이면 지금처럼 낱말
    assert news.parse_query("삼성전자 실적", extra) == (["삼성전자"], ["실적"])
    assert news.parse_query("skb 실적") == (["SKB"], ["실적"])


def test_news_label_uses_the_table_for_new_companies() -> None:
    co = Companies([*SEED, SAMSUNG])
    doc = news.screen_doc("a1", ["00126380"], "언론사", date(2026, 1, 1), "제목", None, None,
                          None, None, companies=co)
    assert doc["company"] == "삼성전자"
    assert news.screen_doc("a2", ["00243988"], "언론사", date(2026, 1, 1), "제목", None, None,
                           None, None)["company"] == "SKB"
