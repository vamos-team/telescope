"""분해추정(#497) 시험. LLM은 산식·피연산자 cite·가정만 내고, 값 확인과 계산은 코드가 한다."""

import pytest
from job_shell.jobs.models import JobType
from job_shell.jobs.results import check_result

from analysis.nodes.estimate import (
    ESTIMATE_DEADLINE_WARNING,
    ESTIMATE_FAILED_WARNING,
    EstimateOut,
    EstimateRejected,
    build_estimate,
    evaluate,
)
from test_analysis_graph import FakeLLM, claim, run
from test_analysis_prompts import blocks

CELL = "[SKT_2026Q1_is#r7c0]"
TEXT_LINE = {"cite": "[doc:88]", "source": "공시", "company": "SKT", "label": "SKT 2025Q4 공시 · 유형자산", "value": None,
             "unit": None, "edited": False, "publishedDate": "2026-03-10",
             "text": "AI 데이터센터 설비 취득액은 3,600억원이며 내용연수 8년으로 정액 상각한다."}
CELL_LINE = {"cite": CELL, "source": "공시", "company": "SKT", "label": "감가상각비", "value": 905.2, "unit": "십억원",
             "edited": False, "publishedDate": "2026-05-15", "text": None}
LINES = {"[doc:88]": TEXT_LINE, CELL: CELL_LINE}
FLAGS = {c: {"sameCompany": True} for c in LINES}


def proposal(**kw) -> EstimateOut:
    base = {"possible": True, "target": "SKT AI DC 연간 감가상각비", "formula": "asset / life",
            "operands": [{"name": "asset", "cite": "[doc:88]", "value": 3600, "unit": "억원"},
                         {"name": "life", "cite": "[doc:88]", "value": 8, "unit": "년"}],
            "assumptions": [], "unit": "십억원"}
    return EstimateOut.model_validate({**base, **kw})


# ---------- 코드 계산 ----------

def test_code_converts_units_and_computes():
    est = build_estimate(proposal(), LINES, FLAGS)
    assert (est["value"], est["unit"]) == (45.0, "십억원")  # 3,600억원 = 360십억원, / 8년
    assert est["text"] == "SKT AI DC 연간 감가상각비 추정 45.0십억원"
    assert [(o["cite"], o["value"], o["unit"], o["publishedDate"]) for o in est["operands"]] == [
        ("[doc:88]", 3600, "억원", "2026-03-10"), ("[doc:88]", 8, "년", "2026-03-10")]


def test_table_cell_value_comes_from_line_not_llm():
    out = proposal(formula="q * 4 * share",
                   operands=[{"name": "q", "cite": CELL, "value": 999, "unit": "조원"}],
                   assumptions=[{"name": "share", "value": 10, "unit": "%", "reason": "AI DC 비중 가정"}])
    est = build_estimate(out, LINES, FLAGS)
    assert est["operands"][0]["value"] == 905.2  # LLM이 쓴 999조원이 아니라 근거 줄 값
    assert est["value"] == 362.1  # 905.2 × 4 × 10%
    assert est["text"].endswith("(가정 1개 포함)")


def test_percent_result_is_scaled_back():
    out = proposal(formula="part / whole", unit="%",
                   operands=[{"name": "part", "cite": "[doc:88]", "value": 3600, "unit": "억원"},
                             {"name": "whole", "cite": CELL}])
    assert build_estimate(out, LINES, FLAGS)["value"] == 39.8  # 360 / 905.2 × 100


@pytest.mark.parametrize(("kw", "reason"), [
    ({"formula": "asset / life * 100"}, "상수 100"),
    ({"formula": "asset"}, "모두"),
    ({"formula": "__import__('os')"}, "formula"),
    ({"operands": [{"name": "asset", "cite": "[doc:99]", "value": 1, "unit": "억원"},
                   {"name": "life", "cite": "[doc:88]", "value": 8, "unit": "년"}]}, "후보에 없는"),
    ({"operands": [{"name": "asset", "cite": "[doc:88]", "value": 4000, "unit": "억원"},
                   {"name": "life", "cite": "[doc:88]", "value": 8, "unit": "년"}]}, "4000억원이 없습니다"),
    ({"operands": [{"name": "asset", "cite": "[doc:88]", "value": 3600, "unit": "억원"},
                   {"name": "life", "cite": "[doc:88]", "value": 0, "unit": None}]}, "없습니다"),
    ({"unit": "원"}, "unit은"),
    ({"formula": "life / life2", "operands": [{"name": "life", "cite": "[doc:88]", "value": 8, "unit": "년"},
                                               {"name": "life2", "cite": "[doc:88]", "value": 8, "unit": "년"}]}, "금액"),
])
def test_rules_reject_bad_proposals(kw, reason):
    with pytest.raises(EstimateRejected, match=reason):
        build_estimate(proposal(**kw), LINES, FLAGS)


def test_edited_or_other_company_line_cannot_be_operand():
    with pytest.raises(EstimateRejected, match="수정값"):
        build_estimate(proposal(), {**LINES, "[doc:88]": {**TEXT_LINE, "edited": True}}, FLAGS)
    with pytest.raises(EstimateRejected, match="다른 회사"):
        build_estimate(proposal(), LINES, {"[doc:88]": {"sameCompany": False}})


def test_division_by_zero_is_rejected():
    with pytest.raises(EstimateRejected, match="0으로"):
        evaluate("a / (b - b)", {"a": 1.0, "b": 2.0})


def test_target_with_unknown_number_is_replaced():
    est = build_estimate(proposal(target="2027년 AI DC 777억 규모"), LINES, FLAGS)
    assert est["target"] == "추정값"


def test_prompt_example_is_accepted_by_code():
    data, output = blocks("estimate")
    lines = {c["cite"]: {**c, "publishedDate": "2026-03-10"} for c in data["candidates"]}
    est = build_estimate(EstimateOut.model_validate(output), lines, {c: {"sameCompany": True} for c in lines})
    assert (est["value"], est["unit"]) == (45.0, "십억원")


# ---------- 그래프 ----------

def stuck_judge(data, _):
    """m1.0은 끝내 직접 근거가 없다. 다른 주장은 충분."""
    if data["claim"]["id"] == "m1.0":
        ev = [{"cite": c["cite"], "fit": "하위 요소만 보여 줌", "ok": False} for c in data["candidates"][:2]]
        return {"evidence": ev, "verdict": "부족", "need": "직접 수치가 필요합니다.", "nextQuery": None}
    ev = [{"cite": c["cite"], "fit": "같은 계정의 근거", "ok": True} for c in data["candidates"][:2]]
    return {"evidence": ev, "verdict": "충분" if ev else "부족", "need": None, "nextQuery": None}


def good_estimate(data, _):
    assert data["claim"]["id"] == "m1.0"
    assert CELL in {c["cite"] for c in data["candidates"]}
    return {"possible": True, "target": "SKT AI DC 연간 감가상각비", "formula": "q * 4 * share",
            "operands": [{"name": "q", "cite": CELL, "value": None, "unit": None}],
            "assumptions": [{"name": "share", "value": 10, "unit": "%", "reason": "AI DC 비중 가정"}], "unit": "십억원"}


def estimate_write(data, _):
    est = next(c["estimate"] for c in data["claims"] if c["id"] == "m1.0")
    return {"overall": {"verdict": "부족", "text": f"직접 근거는 없고 {est['text']}입니다."},
            "note": "## 근거 보강이 필요한 주장\n\n- **부족** · 추정 999십억원", "insights": [], "findings": []}


def test_insufficient_claim_gets_code_computed_estimate():
    result, llm, _ = run(FakeLLM(judge=stuck_judge, estimate=good_estimate, write=estimate_write))
    assert check_result(JobType.ANALYSIS, result) is None
    c = claim(result, "m1.0")
    assert c["verdict"] == "부족"  # 추정은 판정을 올리지 않는다
    assert c["basis"] == "estimate"
    est = c["estimate"]
    assert (est["value"], est["unit"], est["formula"]) == (362.1, "십억원", "q * 4 * share")
    assert est["operands"][0]["publishedDate"] == "2026-05-15"
    # 코드가 계산한 추정 숫자는 글에 쓸 수 있고, 근거 없는 숫자(999)는 비운다
    assert "362.1십억원" in result["review"]["overall"]["text"]
    assert result["meta"]["blankedTexts"] == ["review.note"]
    # 직접 근거로 판정한 주장은 fact
    assert {x["basis"] for x in result["review"]["claims"] if x["id"] != "m1.0"} <= {"fact", "none"}
    assert llm.count("estimate") == 1


def test_rejected_proposal_gets_one_retry():
    calls = []

    def flaky(data, messages):
        calls.append(messages)
        out = good_estimate(data, messages)
        return {**out, "formula": "q * 400 * share"} if len(calls) == 1 else out

    result, llm, _ = run(FakeLLM(judge=stuck_judge, estimate=flaky))
    assert claim(result, "m1.0")["estimate"]["value"] == 362.1
    assert llm.count("estimate") == 2
    assert "상수 400" in calls[1][-1]["content"]


def test_estimate_failure_keeps_job_and_warns():
    result, *_ = run(FakeLLM(judge=stuck_judge, estimate=lambda d, m: {"possible": True, "formula": "x"}))
    c = claim(result, "m1.0")
    assert c["basis"] == "none" and "estimate" not in c
    assert ESTIMATE_FAILED_WARNING in result["meta"]["warnings"]


def test_not_possible_means_no_estimate():
    result, llm, _ = run(FakeLLM(judge=stuck_judge))
    assert "estimate" not in claim(result, "m1.0") and llm.count("estimate") == 1


def test_deadline_skips_estimate():
    result, llm, _ = run(FakeLLM(judge=stuck_judge, estimate=good_estimate), deadline_seconds=0)
    assert llm.count("estimate") == 0
    assert ESTIMATE_DEADLINE_WARNING in result["meta"]["warnings"]
