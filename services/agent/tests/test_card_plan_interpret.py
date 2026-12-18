import json
from datetime import date

import pytest
from job_shell.jobs.pipeline import PipelineError

from card_plan.interpret import AboutProduct, NoCompany, confirm, interpret
from card_plan.models import Interpretation

AS_OF = date(2025, 9, 30)
ACC = ["revenue", "op_income", "net_income", "capex"]


def _raw(**kw) -> Interpretation:
    base = {"companies": ["SKT"], "periods": [], "accounts": [], "keywords": [], "query": "q"}
    return Interpretation(**(base | kw))


def test_confirm_drops_unknown_values():
    out = confirm(_raw(companies=["SKT", "삼성"], periods=["2025Q3"], accounts=["op_income", "sales"]), AS_OF, ACC)
    assert out.companies == ["SKT"] and out.accounts == ["op_income"]


def test_confirm_dedupes_companies():
    assert confirm(_raw(companies=["SK텔레콤", "SKT", "LG유플러스"]), AS_OF, ACC).companies == ["SKT", "LGU+"]


def test_confirm_drops_future_periods_and_defaults_to_latest_quarter():
    raw = _raw(periods=["2025Q4"])
    assert confirm(raw, AS_OF, ACC).periods == ["2025Q3"]
    assert confirm(raw, date(2025, 8, 15), ACC).periods == ["2025Q2"]


def test_confirm_keeps_past_and_current_year():
    # 2025년은 기준 시점(2025-09-30)에 진행 중이다. 공시된 분기만 쓰는 일은 후보 찾기가 한다
    assert confirm(_raw(periods=["2024", "2025", "2026"]), AS_OF, ACC).periods == ["2024", "2025"]


def test_confirm_drops_malformed_periods():
    assert confirm(_raw(periods=["2025Q5", "25Q1", "2025Q1"]), AS_OF, ACC).periods == ["2025Q1"]


def test_confirm_without_company_raises_no_company():
    with pytest.raises(NoCompany):
        confirm(_raw(companies=["삼성"]), AS_OF, ACC)


def test_interpret_sends_prompt_and_choices_to_llm():
    seen = {}

    def llm(messages, schema):
        seen["user"] = json.loads(messages[-1]["content"])
        return {"companies": ["SKT"], "periods": ["2025Q3"], "accounts": ["op_income"], "keywords": ["해킹"], "query": "q"}

    out = interpret(llm, "SKT 해킹 사태로 영업이익 감소", AS_OF, ACC)
    assert seen["user"]["prompt"] == "SKT 해킹 사태로 영업이익 감소" and seen["user"]["accounts"] == ACC
    assert seen["user"]["as_of_date"] == "2025-09-30"
    assert out.companies == ["SKT"] and out.keywords == ["해킹"]


def test_interpret_retries_once_then_fails():
    calls = []

    def llm(messages, schema):
        calls.append(1)
        return {"wrong": True}

    with pytest.raises(PipelineError):
        interpret(llm, "SKT", AS_OF, ACC)
    assert len(calls) == 2


@pytest.mark.parametrize(("about", "companies"), [("service", []), ("canvas", ["SKT"])])
def test_interpret_raises_about_before_company_check(about, companies):
    """서비스·캔버스를 묻는 문장은 회사가 없어도(NoCompany) 있어도 AboutProduct다(#1036)."""
    def llm(messages, schema):
        assert "about" in schema["properties"]
        return {"companies": companies, "periods": [], "accounts": [], "keywords": [], "query": "", "about": about}

    with pytest.raises(AboutProduct) as e:
        interpret(llm, "누가 만들었어?", AS_OF, ACC)
    assert e.value.topic == about
