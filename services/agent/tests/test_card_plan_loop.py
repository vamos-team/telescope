"""도구 호출 루프(#615): 상한, 마감 강제, 글만 낸 답, 틀린 마감 인자, 도구 오류."""

import json

from card_plan.llm import Reply
from card_plan.loop import FORCE, NUDGE, run_loop
from card_plan.models import Interpretation
from card_plan.tools import Toolbox
from tests.card_plan_fakes import ALLOWED, CTX, IS_TABLE, FakeRetrieval, ScriptedLLM, call

INTERP = Interpretation(companies=["SKT"], periods=["2025Q3"], accounts=["op_income"], keywords=["해킹"], query="q", about="none")
PLAN = {"cards": [], "links": []}


def _box(retrieval=None) -> Toolbox:
    return Toolbox(CTX, {"allowed_documents": ALLOWED}, retrieval or FakeRetrieval(), INTERP)


def test_submit_ends_loop_and_tool_results_are_fed_back():
    llm = ScriptedLLM([Reply(None, [call("get_filing_table", {"table_id": IS_TABLE}, 1)]),
                       Reply(None, [call("submit_plan", PLAN, 2)])])
    box = _box()
    got = run_loop(llm, "s", "u", box)
    assert got.plan is not None and got.calls == 1 and not got.forced
    tool_msg = llm.seen[1][0][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "get_filing_table-1"
    assert json.loads(tool_msg["content"])["table_id"] == IS_TABLE
    assert IS_TABLE in box.ledger.tables


def test_call_limit_forces_submit():
    many = [Reply(None, [call("get_filing_table", {"table_id": IS_TABLE}, i)]) for i in range(3)]
    llm = ScriptedLLM([*many, Reply(None, [call("submit_plan", PLAN, 9)])])
    got = run_loop(llm, "s", "u", _box(), max_calls=2)
    assert got.forced and got.plan is not None
    # 두 번 부른 뒤 세 번째 요청부터 마감 도구를 강제한다
    assert [choice for *_, choice in llm.seen][:2] == ["auto", "auto"]
    assert llm.seen[2][2] == "submit_plan"
    assert llm.seen[2][0][-1] == {"role": "user", "content": FORCE}


def test_deadline_forces_submit():
    ticks = iter([0.0, 0.0, 500.0, 500.0])
    llm = ScriptedLLM([Reply(None, [call("get_filing_table", {"table_id": IS_TABLE}, 1)]),
                       Reply(None, [call("submit_plan", PLAN, 2)])])
    got = run_loop(llm, "s", "u", _box(), deadline_seconds=100, clock=lambda: next(ticks))
    assert got.forced and llm.seen[1][2] == "submit_plan"


def test_text_only_answer_is_nudged_then_gives_up():
    llm = ScriptedLLM([Reply("글", []), Reply("글", []), Reply("글", [])])
    got = run_loop(llm, "s", "u", _box())
    assert got.plan is None
    assert [m["content"] for m in llm.seen[-1][0] if m["role"] == "user"][-2:] == [NUDGE, NUDGE]


def test_bad_plan_gets_one_retry():
    llm = ScriptedLLM([Reply(None, [call("submit_plan", {"cards": [{"key": "a"}]}, 1)]),
                       Reply(None, [call("submit_plan", PLAN, 2)])])
    got = run_loop(llm, "s", "u", _box())
    assert got.plan is not None
    assert json.loads(llm.seen[1][0][-1]["content"])["error"] == "BAD_PLAN"
    llm = ScriptedLLM([Reply(None, [call("submit_plan", {"cards": "x"}, i)]) for i in range(2)])
    assert run_loop(llm, "s", "u", _box()).plan is None


def test_tool_errors_go_back_to_llm_not_fail_job():
    box = _box()
    missing = json.loads(box.run("get_filing_table", json.dumps({"table_id": "20251114000100:X"})))
    assert missing["error"] == "TABLE_NOT_FOUND"
    assert json.loads(box.run("get_filing_table", "{"))["error"] == "BAD_ARGUMENTS"
    assert json.loads(box.run("no_such_tool", "{}"))["error"] == "UNKNOWN_TOOL"
    assert json.loads(box.run("submit_plan", "{}"))["error"] == "UNKNOWN_TOOL"

    class Down(FakeRetrieval):
        def call(self, *a, **k):
            raise TimeoutError

    assert json.loads(_box(Down()).run("search_filing_tables", json.dumps({"q": "x"})))["error"] == "UNAVAILABLE"


def test_forced_loop_gives_up_when_model_keeps_calling_lookup_tools():
    """Claude는 도구 강제를 auto로 보내 조회만 계속 부를 수 있다. 강제 뒤 정한 횟수 안에 제출이 없으면 끝낸다(#983 리뷰)."""
    from card_plan.loop import MAX_FORCED_TURNS

    lookups = [Reply(None, [call("get_filing_table", {"table_id": IS_TABLE}, i)]) for i in range(50)]
    llm = ScriptedLLM(lookups)
    got = run_loop(llm, "s", "u", _box(), max_calls=1)
    assert got.forced and got.plan is None
    assert len(llm.seen) == 1 + MAX_FORCED_TURNS   # 상한 전 1번 + 강제 뒤 MAX_FORCED_TURNS번


def test_forced_loop_still_accepts_submit_within_budget():
    lookups = [Reply(None, [call("get_filing_table", {"table_id": IS_TABLE}, i)]) for i in range(2)]
    llm = ScriptedLLM([*lookups, Reply(None, [call("submit_plan", PLAN, 9)])])
    got = run_loop(llm, "s", "u", _box(), max_calls=1)
    assert got.forced and got.plan is not None
