"""요청의 회사 목록(#917, ai-contract 2.14). 지금 4곳은 모듈마다의 예전 규칙 그대로이고, 고정 4곳 밖의 회사만 요청에서 더한다.
목록이 없으면 지금과 같다."""

from datetime import date

import pytest
from job_shell.jobs.pipeline import PipelineError

from analysis import companies
from analysis.nodes.expand import _chart_args, chart_companies
from analysis.retrieval import CORP_CODES
from analyst.input import _induty_code, _same_company, _target
from card_plan.interpret import NoCompany, confirm
from card_plan.models import Interpretation
from card_plan.tools import LIVE_SPEC, _corp, _with_companies
from prediction.pipeline import COMPANY_TARGETS
from report.scope import opinion_companies
from summary.documents import public_title


def company(short, corp, stock, enabled=True, name=None):
    return {"corp_code": corp, "short_name": short, "name": name or short, "stock_code": stock, "industry": "TELECOM",
            "industry_name": "통신", "enabled": enabled}


PAYLOAD = {"companies": [
    company("SKT", "00159023", "017670"), company("SKB", "00243988", None),          # 고정 4곳은 버린다
    company("삼성전자", "00126380", "005930", name="삼성전자"),
    company("비상장", "00000001", None), company("꺼짐", "00000002", "000002", enabled=False),
    company("삼성전자", "00000003", "000003"),                                         # 이름이 겹치면 버린다
    {"corp_code": "12", "short_name": "X"}, "잘못된 항목",
]}


def run(fn, payload=PAYLOAD):
    """요청의 회사 목록을 정해 둔 채로 fn을 부른다(파이프라인 입구와 같은 감싸기)."""
    return companies.scoped(lambda ctx, p: fn())(None, payload)


def test_parse_keeps_only_valid_companies_outside_the_fixed_four():
    got = companies.parse(PAYLOAD)
    assert [c.short_name for c in got] == ["삼성전자", "비상장", "꺼짐"]
    assert got[1].listed is False and got[2].enabled is False


def test_without_a_list_everything_is_as_before():
    assert companies.extra() == ()
    assert companies.names(("SKT", "KT")) == ("SKT", "KT")
    assert companies.codes_by_name(CORP_CODES) == CORP_CODES
    assert chart_companies() == frozenset({"SKT", "KT", "LGU+"})
    assert opinion_companies() == ("SKT", "KT", "LGU+")
    assert run(lambda: companies.extra(), {}) == ()


def test_the_list_is_only_visible_inside_the_job():
    assert run(lambda: [c.short_name for c in companies.extra()]) == ["삼성전자", "비상장", "꺼짐"]
    assert companies.extra() == ()                                   # 작업이 끝나면 지운다


def test_selectable_lists_add_enabled_and_listed_new_companies():
    assert run(lambda: companies.names(("SKT", "KT", "LGU+", "SKB"))) == ("SKT", "KT", "LGU+", "SKB", "삼성전자", "비상장")
    assert run(chart_companies) == frozenset({"SKT", "KT", "LGU+", "삼성전자"})
    assert run(opinion_companies) == ("SKT", "KT", "LGU+", "삼성전자")
    assert run(lambda: _chart_args("v2:kpis:삼성전자:y:consolidated:eok"))["company"] == "삼성전자"
    assert _chart_args("v2:kpis:삼성전자:y:consolidated:eok") is None


def test_name_mapping_includes_disabled_new_companies_but_keeps_the_old_skb_rule():
    codes = run(lambda: companies.codes_by_name(CORP_CODES))
    assert codes["삼성전자"] == "00126380" and codes["꺼짐"] == "00000002"
    assert "SKB" not in codes                                          # 검토 문서 검색은 예전처럼 SKB로 좁히지 않는다
    title = run(lambda: public_title({}, {"doc_version": "ir:00126380:2025Q3@abc", "published_date": "2025-11-01"}))
    assert title.startswith("삼성전자 2025년 3분기")


def test_analyst_target_for_new_listed_company_and_old_rules_unchanged():
    target = run(lambda: _target("삼성전자"))
    assert (target.stock_code, target.corp_code, target.induty_code) == ("005930", "00126380", "")
    assert _target("SKB") == COMPANY_TARGETS["SKT"]                    # 예전처럼 SKB는 SKT로 예측
    for bad in ("비상장", "꺼짐", "없는회사"):
        with pytest.raises(PipelineError):
            run(lambda: _target(bad))
    with pytest.raises(PipelineError):
        _target("삼성전자")                                            # 목록이 없으면 예전처럼 지원하지 않음
    assert run(lambda: _same_company("삼성전자", "삼성전자")) is True
    assert run(lambda: _same_company(None, "삼성전자")) is False       # 회사 모르는 자료는 새 회사와 같지 않다
    assert _same_company("SKT", "SKT") is True and _same_company("SKB", "SKT") is False  # 예전 비교 그대로


def test_new_company_industry_code_comes_from_the_version_and_old_companies_keep_the_table():
    new = run(lambda: _target("삼성전자"))
    assert _induty_code(new, {"induty_code": "264"}) == "264"
    assert _induty_code(new, {"induty_code": None}) is None and _induty_code(new, {}) is None
    assert _induty_code(new, {"induty_code": "  "}) is None
    assert _induty_code(COMPANY_TARGETS["KT"], {"induty_code": "61220"}) == "612"      # 지금 4곳은 고정 표 값
    assert _induty_code(_target("SKB"), {"induty_code": "61299"}) == "61220"


def test_card_plan_accepts_new_companies_by_short_or_full_name():
    raw = Interpretation(companies=["삼성전자", "꺼짐"], periods=["2025Q3"], accounts=[], keywords=[], query="q", about="none")
    got = run(lambda: confirm(raw, date(2025, 12, 31), []))
    assert got.companies == ["삼성전자"]                               # 꺼진 회사는 고를 수 없다
    with pytest.raises(NoCompany):
        confirm(raw, date(2025, 12, 31), [])                           # 목록이 없으면 예전처럼 모르는 회사
    assert run(lambda: _corp("삼성전자")) == "00126380"
    enum = run(lambda: _with_companies(LIVE_SPEC))["function"]["parameters"]["properties"]["company"]["enum"]
    assert enum == ["SKT", "KT", "LGU+", "SKB", "삼성전자", "비상장"]
    assert _with_companies(LIVE_SPEC) is LIVE_SPEC                     # 새 회사가 없으면 설명 그대로
