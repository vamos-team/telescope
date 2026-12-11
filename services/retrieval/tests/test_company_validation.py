"""화면 요청의 회사 검증이 판의 대상 회사 표를 따른다(#912). 모르는 회사의 응답은 예전 Literal 검증과 같다."""
import shutil
from pathlib import Path
from typing import Literal

import duckdb
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from errors import InvalidQuery
from stores.companies import Companies, Target
from stores.duckdb import xbrl
from tests.conftest import FIXTURE, VERSION
from viz.presets import build_preset

TARGETS_FILE = "with-targets.duckdb"
TARGETS_VERSION = {"id": 2, "duckdbPath": TARGETS_FILE}


@pytest.fixture
def targets_version(data_root: Path) -> dict:
    """테스트 판 사본에 대상 회사 표(SKT·KT·삼성전자, SKB는 비상장)를 더한 판. 다른 테스트의 판과 섞이지 않는다."""
    path = data_root / TARGETS_FILE
    if not path.exists():
        shutil.copyfile(data_root / FIXTURE, path)
        con = duckdb.connect(str(path))
        con.execute("CREATE SCHEMA IF NOT EXISTS market")
        con.execute("CREATE TABLE market.target_company (corp_code VARCHAR PRIMARY KEY, short_name VARCHAR NOT NULL,"
                    " name VARCHAR NOT NULL, stock_code VARCHAR, news_queries VARCHAR[] NOT NULL,"
                    " position INTEGER NOT NULL)")
        con.executemany("INSERT INTO market.target_company VALUES (?, ?, ?, ?, ?, ?)",
                        [("00159023", "SKT", "SK텔레콤", "017670", ["SK텔레콤"], 0),
                         ("00190321", "KT", "KT", "030200", ["KT"], 1),
                         ("00126380", "삼성전자", "삼성전자", "005930", ["삼성전자"], 2),
                         ("00243988", "SKB", "SK브로드밴드", None, ["SK브로드밴드"], 3)])
        con.close()
    return TARGETS_VERSION


def _old_literal_detail(field: str, value, annotation) -> list:
    """#912 전 요청 모델(Literal)이 같은 값에 돌려주던 422 본문의 detail."""
    class Old(BaseModel):
        x: annotation

    app = FastAPI()

    @app.post("/")
    def handler(body: Old) -> None:
        return None

    detail = TestClient(app).post("/", json={"x": value}).json()["detail"]
    for d in detail:
        d["loc"] = ["body", field, *d["loc"][2:]]
    return detail


def test_unknown_news_company_keeps_the_old_response(api) -> None:
    res = api.post("/internal/v1/news/search", json={"dataVersion": VERSION, "company": ["SKT", "SK브로드밴드"]})
    old = _old_literal_detail("company", ["SKT", "SK브로드밴드"], list[Literal["SKT", "KT", "LGU+", "SKB"]])
    assert res.status_code == 422 and res.json() == {"detail": old}


def test_unknown_chart_company_keeps_the_old_response(api) -> None:
    res = api.post("/internal/v1/viz/chart", json={"dataVersion": VERSION, "kind": "kpis", "company": "SK브로드밴드"})
    old = _old_literal_detail("company", "SK브로드밴드", Literal["SKT", "KT", "LGU+"])
    assert res.status_code == 422 and res.json() == {"detail": old}


def test_news_accepts_a_company_only_in_the_table(api, targets_version) -> None:
    res = api.post("/internal/v1/news/search", json={"dataVersion": targets_version, "company": ["삼성전자"]})
    assert res.status_code == 200 and res.json()["total"] == 0          # 이 판에 그 회사 기사는 없다
    # 지금 4곳은 표에서 빠져도 받는다(LGU+), 예전 판은 지금처럼 새 회사를 모른다
    assert api.post("/internal/v1/news/search",
                    json={"dataVersion": targets_version, "company": ["LGU+", "SKB"]}).status_code == 200
    assert api.post("/internal/v1/news/search",
                    json={"dataVersion": VERSION, "company": ["삼성전자"]}).status_code == 422
    bad = api.post("/internal/v1/news/search", json={"dataVersion": targets_version, "company": ["없는회사"]})
    assert bad.status_code == 422 and "'삼성전자'" in bad.json()["detail"][0]["msg"]


def test_chart_company_and_peers_follow_listed_companies_in_the_table(api, targets_version) -> None:
    res = api.post("/internal/v1/viz/chart", json={"dataVersion": targets_version, "kind": "kpis",
                                                   "company": "삼성전자"})
    assert res.status_code == 200, res.text
    assert res.json()["companies"] == ["삼성전자"]
    peer = api.post("/internal/v1/viz/chart", json={"dataVersion": targets_version, "kind": "peer_opm"}).json()
    assert peer["companies"] == ["SKT", "KT", "삼성전자"]                # 비상장(SKB)·표에 없는 회사(LGU+)는 빠진다
    assert peer["title"] == "3사 영업이익률 순위"
    for company in ("SKB", "LGU+"):
        assert api.post("/internal/v1/viz/chart", json={"dataVersion": targets_version, "kind": "kpis",
                                                        "company": company}).status_code == 422


def test_old_version_peers_stay_the_three_listed_companies(api) -> None:
    peer = api.post("/internal/v1/viz/chart", json={"dataVersion": VERSION, "kind": "peer_opm"}).json()
    assert peer["companies"] == ["SKT", "KT", "LGU+"]
    assert peer["title"] == "3사 영업이익률 순위" and peer["subtitle"].startswith("3사 · 각 사 자회사 포함")


def test_build_preset_rejects_unknown_company_for_mcp(cur) -> None:
    # MCP 입구(build_chart)는 화면 HTTP 검증을 거치지 않으므로 계산 전에 막는다
    with pytest.raises(InvalidQuery, match="알 수 없는 회사"):
        build_preset(cur, "kpis", "삼성전자", "y", "consolidated", "eok", as_of=None,
                     same=xbrl.same_matches(cur), data_version_id=1)


def test_listed_and_screen_names() -> None:
    co = Companies([Target("00159023", "SKT", "SK텔레콤", "017670"), Target("00190321", "KT", "KT", "030200")])
    assert co.listed_names() == ["SKT", "KT"]
    assert Companies().listed_names() == ["SKT", "KT", "LGU+"]
    assert Companies().screen_names() == ["SKT", "KT", "LGU+", "SKB"]


def test_listed_names_use_the_table_short_name_like_research() -> None:
    # SKB에 종목코드가 생겨도 research(회사 표 짧은 이름 SKB)와 같은 이름으로 받는다(PR #924 리뷰)
    skb = Target("00243988", "SKB", "SK브로드밴드", "123456")
    co = Companies([Target("00159023", "SKT", "SK텔레콤", "017670"), skb])
    assert co.listed_names() == ["SKT", "SKB"]
    assert co.code_of("SKB") == "00243988"
