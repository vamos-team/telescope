"""프롬프트 업종 자리(#917 ③). 목록이 없거나 업종이 통신뿐이면 예전 문장("당신은 통신사 …") 그대로이고, 다른 업종이면
그 업종으로 바뀐다. 평가는 다시 돌리지 않으므로(#917 결정) 지금 회사의 문장이 글자 그대로 같은지를 여기서 지킨다."""

from pathlib import Path

import pytest

from analysis import companies
from analysis.llm import system_prompt as analysis_prompt
from analyst.write import load_prompt as analyst_prompt
from card_plan.llm import system_prompt as card_plan_prompt
from report.pipeline import system_prompt as report_prompt
from summary.write import load_system_prompt as summary_prompt

ROOT = Path(__file__).resolve().parents[1]
SYSTEMS = ["analyst", "analysis", "card_plan", "report", "summary"]
RENDER = {
    "analysis": lambda: analysis_prompt("judge"),
    "card_plan": lambda: card_plan_prompt("agent"),
    "report": report_prompt,
    "analyst": lambda: companies.fill_industry(analyst_prompt()[0]),
    "summary": lambda: companies.fill_industry(summary_prompt()[0]),
}


def company(industry_name, enabled=True):
    return {"corp_code": "00159023", "short_name": "SKT", "name": "SK텔레콤", "stock_code": "017670",
            "industry": "X", "industry_name": industry_name, "enabled": enabled}


def under(payload, fn):
    return companies.scoped(lambda ctx, p: fn())(None, payload)


@pytest.mark.parametrize("name", SYSTEMS)
def test_each_system_prompt_has_one_industry_slot(name):
    text = (ROOT / name / "prompts" / "system.md").read_text(encoding="utf-8")
    assert text.count(companies.INDUSTRY_SLOT) == 1 and "통신사" not in text


@pytest.mark.parametrize("name", SYSTEMS)
@pytest.mark.parametrize("payload", [{}, {"companies": [company("통신"), company("통신")]},
                                     {"companies": [company("통신"), company("반도체", enabled=False)]}])
def test_current_companies_render_the_old_sentence(name, payload):
    text = under(payload, RENDER[name])
    assert "당신은 통신사 " in text and companies.INDUSTRY_SLOT not in text


@pytest.mark.parametrize("name", SYSTEMS)
def test_other_industries_replace_the_telecom_premise(name):
    one = under({"companies": [company("반도체")]}, RENDER[name])
    many = under({"companies": [company("통신"), company("반도체")]}, RENDER[name])
    assert "당신은 반도체 업종 회사 " in one and "통신사" not in one
    assert "당신은 통신·반도체 업종 회사 " in many


def test_outside_a_job_the_default_is_telecom():
    assert companies.industry_company() == "통신사"
