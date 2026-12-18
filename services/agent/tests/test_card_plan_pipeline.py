"""카드 구성 파이프라인(#615): 해석 → 도구 호출 루프 → 배치안 확인. 가짜 LLM·가짜 retrieval로 본다."""

import json
from datetime import date

import pytest
from job_shell.jobs.pipeline import JobContext, PipelineError

from card_plan.llm import Reply, system_prompt
from card_plan.pipeline import ABOUT_ANSWERS, ACCOUNTS, NO_COMPANY, NO_DATA_VERSION, TEAM, make_card_plan_pipeline
from card_plan.verify import NO_PLAN
from tests.card_plan_fakes import (
    ALLOWED,
    CTX,
    IS_TABLE,
    NOTE_TABLE,
    FakeInterpretLLM,
    FakeRetrieval,
    ScriptedLLM,
    call,
)

PAYLOAD = {"prompt": "SKT 해킹 사태로 영업이익 감소", "allowed_documents": ALLOWED, "canvas": None}


def _script() -> ScriptedLLM:
    return ScriptedLLM([
        Reply(None, [call("search_filing_tables", {"q": "SKT 기타영업비용"}, 1),
                     call("find_in_document", {"document_version_id": "88", "keywords": ["해킹", "침해"]}, 2)]),
        Reply(None, [call("get_filing_table", {"table_id": IS_TABLE}, 3),
                     call("get_filing_table", {"table_id": NOTE_TABLE}, 4)]),
        Reply(None, [call("submit_plan", {
            "cards": [{"key": "a", "kind": "table", "table_id": IS_TABLE, "rows": [0, 5], "cols": [0, 1],
                       "reason": "영업이익이 줄어든 손익계산서"},
                      {"key": "b", "kind": "table", "table_id": NOTE_TABLE, "rows": [3], "cols": [0, 1],
                       "reason": "침해사고 대응 비용"},
                      {"key": "c", "kind": "doc", "document_id": "30", "reason": "사고 대응 비용을 설명한 IR"}],
            "links": [{"source": "c", "target": "b"}, {"source": "b", "target": "a"}]}, 5)]),
    ])


def test_pipeline_end_to_end_with_fakes(caplog):
    retrieval = FakeRetrieval()
    llm = _script()
    with caplog.at_level("INFO", logger="card_plan.pipeline"):
        out = make_card_plan_pipeline(FakeInterpretLLM(), llm, retrieval, ACCOUNTS)(CTX, PAYLOAD)
    assert [c["kind"] for c in out["cards"]] == ["doc", "table", "table"]
    assert out["cards"][0] == {"key": "p1", "kind": "doc", "documentId": "30", "reason": "사고 대응 비용을 설명한 IR"}
    assert out["cards"][1]["tableId"] == IS_TABLE and out["cards"][1]["rows"] == [0, 5]
    # 연결은 바뀐 임시 키로 옮겨지고 memo가 없다
    assert out["links"] == [{"source": "p1", "target": "p3"}, {"source": "p3", "target": "p2"}]
    assert out["meta"] == {"warnings": [], "droppedPicks": 0, "skippedExisting": 0, "toolCalls": 4}
    diagnostic = next(r.message for r in caplog.records if "CARD_PLAN job_id=j status=completed" in r.message)
    assert "interpret_seconds=" in diagnostic and "loop_seconds=" in diagnostic
    assert "tool_stats=" in diagnostic and "get_filing_table" in diagnostic
    assert "해킹 사태로" not in diagnostic
    usage = next(r.message for r in caplog.records if "CARD_PLAN LLM_USAGE job_id=j" in r.message)
    assert "calls=0" in usage and "input_tokens=0" in usage and "output_tokens=0" in usage
    assert "해킹 사태로" not in usage
    # 범위는 도구 인자가 아니라 ctx로 간다
    assert all("as_of_date" not in args for _, args in retrieval.calls)


def test_user_message_has_interpretation_and_canvas():
    llm = _script()
    canvas = {"cards": [{"kind": "table", "tableId": "x:y", "rows": [1], "cols": [0], "memo": "사용자 글"}]}
    make_card_plan_pipeline(FakeInterpretLLM(), llm, FakeRetrieval(), ACCOUNTS)(CTX, {**PAYLOAD, "canvas": canvas})
    user = llm.seen[0][0][1]["content"]
    assert '"companies": ["SKT"]' in user and '"accounts": ["op_income"]' in user
    assert '"canvas_cards": [{"kind": "table", "tableId": "x:y"}]' in user
    assert "사용자 글" not in user


def test_pipeline_no_company_is_empty_success():
    llm = FakeInterpretLLM(companies=["삼성"])
    tool_llm = ScriptedLLM([])
    out = make_card_plan_pipeline(llm, tool_llm, FakeRetrieval(), ACCOUNTS)(CTX, {**PAYLOAD, "prompt": "삼성 실적"})
    assert out == {"cards": [], "links": [], "meta": {"warnings": [NO_COMPANY], "droppedPicks": 0, "skippedExisting": 0,
                                                      "toolCalls": 0}}
    assert llm.calls == 1 and tool_llm.seen == []


MEMBERS = "team VAMOS(김준영, 성민기, 윤혜정, 주윤겸, 안중범, 임진섭)"


@pytest.mark.parametrize(("about", "prompt", "companies", "must"), [
    ("service", "TELESCOPE는 누가 만들었어?", [], ["TELESCOPE", "제작"]),
    ("service", "스텔라 넌 누구야?", [], ["Stella", "제작"]),
    # 회사 이름(SKT)이 읽혀도 자료를 찾지 않고 답한다
    ("canvas", "캔버스 협업 기능은 SKT가 기획한 거야?", ["SKT"], ["캔버스 협업", "고객사 SKT의 기획안이 아니라", "기획하고 개발"]),
])
def test_pipeline_answers_who_made_it_without_search(about, prompt, companies, must):
    """서비스·Stella·캔버스를 묻는 문장: 조회 없이 제작 주체를 답한다(#1036). 화면은 빈 배치안의 warnings[0]을 말풍선에 보인다."""
    llm, tool_llm, retrieval = FakeInterpretLLM(companies=companies, about=about), ScriptedLLM([]), FakeRetrieval()
    out = make_card_plan_pipeline(llm, tool_llm, retrieval, ACCOUNTS)(CTX, {**PAYLOAD, "prompt": prompt})
    answer = out["meta"]["warnings"][0]
    assert TEAM == MEMBERS and MEMBERS in answer and all(m in answer for m in must)
    assert out["cards"] == [] and out["links"] == [] and out["meta"]["warnings"] == [ABOUT_ANSWERS[about]]
    assert llm.calls == 1 and tool_llm.seen == [] and retrieval.calls == []


def test_pipeline_ordinary_prompt_has_no_team_credit():
    out = make_card_plan_pipeline(FakeInterpretLLM(), _script(), FakeRetrieval(), ACCOUNTS)(CTX, PAYLOAD)
    assert out["cards"] and "VAMOS" not in json.dumps(out, ensure_ascii=False)


def test_interpret_prompt_routes_service_and_canvas_questions():
    """문장 해석 지침에 두 유형의 분류 규칙과 제작 주체가 있다(#1036)."""
    text = system_prompt("interpret")
    assert all(s in text for s in ("`about`", "`service`", "`canvas`", "`none`", "Stella", "캔버스 협업", MEMBERS))
    # 반례: 캔버스에 놓아 달라는 요청, Stella를 부르며 자료를 요청하는 문장은 none
    assert "캔버스에 SKT 3분기 매출 표 놓아줘" in text and "스텔라, SKT 해킹 영향 찾아줘" in text


def test_about_answers_tell_user_to_reenter_data_request():
    """질문과 자료 요청이 섞인 문장은 답만 내므로, 자료 요청을 따로 입력하라고 알린다(#1036 리뷰)."""
    assert all(a.endswith("자료 요청은 따로 입력해 주세요.") for a in ABOUT_ANSWERS.values())


def test_pipeline_data_request_calling_stella_runs_search():
    """Stella를 부르며 자료를 요청하는 문장(about=none)은 제작 주체 답 없이 평소처럼 자료를 찾는다."""
    tool_llm = _script()
    out = make_card_plan_pipeline(FakeInterpretLLM(), tool_llm, FakeRetrieval(), ACCOUNTS)(
        CTX, {**PAYLOAD, "prompt": "스텔라, SKT 해킹 영향 찾아줘"})
    assert out["cards"] and tool_llm.seen and "VAMOS" not in json.dumps(out, ensure_ascii=False)


def test_pipeline_without_plan_warns():
    out = make_card_plan_pipeline(FakeInterpretLLM(), ScriptedLLM([]), FakeRetrieval(), ACCOUNTS)(CTX, PAYLOAD)
    assert out["cards"] == [] and out["meta"]["warnings"] == [NO_PLAN]


def test_pipeline_without_data_version_hides_table_tools():
    ctx = JobContext(job_id="j", as_of_date=CTX.as_of_date, allowed_document_version_ids=CTX.allowed_document_version_ids,
                     data_version=None, allowed_document_keys=CTX.allowed_document_keys)
    llm = ScriptedLLM([])
    out = make_card_plan_pipeline(FakeInterpretLLM(), llm, FakeRetrieval(), ACCOUNTS)(ctx, PAYLOAD)
    tools = llm.seen[0][1]
    assert "get_filing_table" not in tools and "list_dashboard_panels" not in tools and "find_in_document" in tools
    assert out["meta"]["warnings"][0] == NO_DATA_VERSION


def test_pipeline_needs_as_of_date():
    ctx = JobContext(job_id="j", as_of_date=None, allowed_document_version_ids=frozenset())
    with pytest.raises(PipelineError, match="기준 시점이 없습니다."):
        make_card_plan_pipeline(FakeInterpretLLM(), ScriptedLLM([]), FakeRetrieval(), ACCOUNTS)(ctx, PAYLOAD)
    assert date(2025, 12, 31) == CTX.as_of_date


def test_live_news_end_to_end_when_switched_on():
    from tests.card_plan_fakes import LIVE_ARTICLE, LIVE_ITEM

    llm = ScriptedLLM([
        Reply(None, [call("search_news", {"company": "SKT", "keywords": ["해킹"]}, 1),
                     call("search_news_live", {"company": "SKT", "query": "SKT 해킹"}, 2)]),
        Reply(None, [call("submit_plan", {"cards": [{"key": "n", "kind": "news", "article_id": LIVE_ARTICLE,
                                                     "reason": "해킹 사고 경위"}], "links": []}, 3)]),
    ])
    payload = {**PAYLOAD, "prompt": "SKT 해킹 사태 관련 뉴스를 찾아 연결해줘"}
    out = make_card_plan_pipeline(FakeInterpretLLM(), llm, FakeRetrieval(), ACCOUNTS, live_news=True)(CTX, payload)
    assert "search_news_live" in llm.seen[0][1]
    assert out["cards"] == [{"key": "p1", "kind": "news", "articleId": LIVE_ARTICLE, "publishedDate": "2025-04-22",
                             "source": "live", "company": "SKT", "item": LIVE_ITEM, "reason": "해킹 사고 경위"}]
    assert out["meta"]["warnings"] == []
    # 꺼 두면 도구를 주지 않는다
    off = ScriptedLLM([])
    make_card_plan_pipeline(FakeInterpretLLM(), off, FakeRetrieval(), ACCOUNTS)(CTX, payload)
    assert "search_news_live" not in off.seen[0][1]
