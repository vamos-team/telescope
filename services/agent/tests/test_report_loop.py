"""보고서 도구 호출 반복(#831, docs/ai/agent-report.md 6.4). 제출을 확인하고, 틀리면 돌려주고, 상한에서 마감을 강제한다."""

from __future__ import annotations

import json
from datetime import date

from card_plan.llm import Reply
from job_shell.jobs.pipeline import JobContext
from report.bundles import bundle_of
from report.loop import CHECK_FAILED, Draft, run_report_loop
from report.scope import Scope
from report.tools import SUBMIT, ReportToolbox
from tests.card_plan_fakes import ScriptedLLM, call

CTX = JobContext(job_id="r1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset())
CARDS = [{"id": "m1", "kind": "memo", "text": "질문"}, {"id": "t1", "kind": "table", "tableId": "T"}]
DRAFT = {"title": "제목", "lead": "요약", "sections": [{"heading": "장", "blocks": [{"id": "b1", "type": "text", "text": "글"}]}]}


def box() -> ReportToolbox:
    bundle = bundle_of({"cards": CARDS}, ["m1", "t1"], "질문")
    return ReportToolbox(CTX, Scope(bundle=bundle, cards={c["id"]: c for c in CARDS}), client=None)  # type: ignore[arg-type]


def submit(i: int = 0, draft: dict | None = None) -> Reply:
    return Reply(content=None, tool_calls=[call(SUBMIT, draft or DRAFT, i)])


def test_good_submit_ends_the_loop():
    result = run_report_loop(ScriptedLLM([submit()]), "s", "u", box(), lambda d: [])

    assert isinstance(result.draft, Draft)
    assert result.draft.sections[0].blocks[0]["id"] == "b1"
    assert (result.resubmits, result.forced) == (0, False)


def test_bad_resubmit_gets_errors_back():
    answers = [["b3: 표 행 99가 없습니다"], []]
    llm = ScriptedLLM([submit(0), submit(1)])

    result = run_report_loop(llm, "s", "u", box(), lambda d: answers.pop(0))

    assert result.draft is not None and result.resubmits == 1
    tool_messages = [m for m in llm.seen[1][0] if m["role"] == "tool"]
    back = json.loads(tool_messages[-1]["content"])
    assert back == {"error": CHECK_FAILED, "problems": ["b3: 표 행 99가 없습니다"]}


def test_loop_fails_after_two_bad_resubmits():
    result = run_report_loop(ScriptedLLM([submit(0), submit(1), submit(2)]), "s", "u", box(), lambda d: ["틀림"])

    assert result.draft is None
    assert result.resubmits == 2


def test_bad_shape_counts_as_a_problem():
    llm = ScriptedLLM([submit(0, {"title": "제목"}), submit(1)])
    result = run_report_loop(llm, "s", "u", box(), lambda d: [])

    assert result.draft is not None and result.resubmits == 1


def test_limit_forces_submit():
    many = Reply(content=None, tool_calls=[call("list_bundle_cards", {}, i) for i in range(30)])
    llm = ScriptedLLM([many, submit()])

    result = run_report_loop(llm, "s", "u", box(), lambda d: [])

    assert llm.seen[1][2] == SUBMIT
    assert result.forced and result.calls == 30 and result.draft is not None


def test_deadline_forces_submit():
    ticks = iter([0.0, 0.0, 250.0, 250.0, 250.0])
    llm = ScriptedLLM([Reply(content=None, tool_calls=[call("list_bundle_cards", {})]), submit()])

    result = run_report_loop(llm, "s", "u", box(), lambda d: [], clock=lambda: next(ticks))

    assert llm.seen[1][2] == SUBMIT and result.forced


def test_text_only_reply_is_nudged_twice():
    llm = ScriptedLLM([Reply(content="글", tool_calls=[])] * 3)

    result = run_report_loop(llm, "s", "u", box(), lambda d: [])

    assert result.draft is None
    assert len(llm.seen) == 3


def test_forced_loop_gives_up_when_model_keeps_calling_lookup_tools():
    """강제 뒤에도 조회만 부르면 정한 횟수 안에 보고서 없이 끝낸다(#983 리뷰)."""
    from report.loop import MAX_FORCED_TURNS

    many = Reply(content=None, tool_calls=[call("list_bundle_cards", {}, i) for i in range(30)])
    lookups = [Reply(content=None, tool_calls=[call("list_bundle_cards", {}, 100 + i)]) for i in range(20)]
    llm = ScriptedLLM([many, *lookups])

    result = run_report_loop(llm, "s", "u", box(), lambda d: [])

    assert result.forced and result.draft is None
    assert len(llm.seen) == 1 + MAX_FORCED_TURNS
