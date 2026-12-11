"""보고서 에이전트 파이프라인(#831, ai-contract 2.21 결과, docs/ai/agent-report.md 5.4·6장)."""

from __future__ import annotations

import json
import threading
import time
from typing import Any

import pytest
from card_plan.llm import Reply
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import PipelineError
from job_shell.jobs.results import check_result
from prediction.schema import Lever
from report.appendix import appendix_of
from report.bundles import bundle_of
from report.pipeline import FAILED_MESSAGE, make_report_pipeline
from report.scope import Scope
from report.tools import SUBMIT
from tests.card_plan_fakes import ScriptedLLM, call
from tests.test_report_opinion import Fakes
from tests.test_report_scope import ALLOWED, CTX, SKT, SOURCES, card, payload

UNIT_TEXT = "4분기 영업이익은 전년보다 증가했다."
CARDS = [card("m1", "memo", text="SKT 영업이익\n왜 늘었나"), card("t1", "table", tableId=SKT, rows=[5], cols=[0]),
         card("d1", "doc", docId="17", title="SKT 4Q25 IR", summary="카드 요약", date="2026-02-10"),
         card("s1", "summary", summaryRunId="30", text="요약 카드 글"),
         card("v1", "analyst_view", analystViewRunId="31", text="BUY 의견 글")]
BUNDLE = ["m1", "t1", "d1", "s1", "v1"]


class FakeClient:
    def call(self, ctx: Any, tool: str, args: dict[str, Any], **_: Any) -> dict[str, Any]:
        if tool == "get_filing_table":
            return {"table_id": SKT, "company": "SKT", "rcept_date": "2026-03-18", "unit": "원",
                    "cols": [{"c": 0, "name": "2025Q4"}],
                    "rows": [{"r": 5, "label": "영업이익", "values": [1_000_000_000_000.0]}], "total_rows": 1}
        if tool == "get_document_unit":
            return {"unit_id": args["unit_id"], "text": UNIT_TEXT, "truncated": False, "next_start_char": None}
        raise AssertionError(tool)


TABLE_BLOCK = {"id": "b2", "type": "table", "cardId": "t1", "rows": [5], "cols": [0], "caption": "영업이익"}
QUOTE_BLOCK = {"id": "b3", "type": "quote", "cardId": "d1", "unitId": "p4", "phrase": "영업이익은 전년보다 증가했다"}


def draft(*blocks: dict[str, Any], text: str = "영업이익은 1조원으로 늘었다 [[b2]].") -> dict[str, Any]:
    return {"title": "SKT 영업이익이 늘었다", "lead": "IR이 증가를 설명한다.",
            "sections": [{"heading": "영업이익", "blocks": [{"id": "b1", "type": "text", "text": text}, *blocks]}]}


def run(llm: ScriptedLLM, cards=CARDS, bundle=BUNDLE, fakes: Fakes | None = None) -> dict[str, Any]:
    fakes = fakes or Fakes()
    pipeline = make_report_pipeline(llm, FakeClient(), SOURCES, fakes.build, fakes.predict)
    return pipeline(CTX, payload(cards, bundle))


def test_pipeline_returns_contract_shape():
    result = run(ScriptedLLM([Reply(content=None, tool_calls=[call(SUBMIT, draft(TABLE_BLOCK))])]))

    assert check_result(JobType.REPORT, result) is None
    report = result["report"]
    assert result["schemaVersion"] == 1
    assert report["bundle"] == {"name": "SKT 영업이익", "cardIds": BUNDLE, "memoCardIds": ["m1"]}
    assert (report["quarter"], report["asOfDate"]) == ("2026년 1분기", "2026-03-31")
    assert report["sections"][0]["blocks"][1]["filled"]["rows"][0]["values"] == [10000.0]
    assert [o["company"] for o in report["opinions"]] == ["SKT"] and report["opinionsSkippedReason"] is None
    assert result["meta"] == {"warnings": [], "resubmits": 0, "toolCalls": 0, "forced": False}


def test_report_without_tables_uses_quotes_only():
    cards = [c for c in CARDS if c["id"] != "t1"]
    result = run(ScriptedLLM([Reply(content=None, tool_calls=[call(SUBMIT, draft(QUOTE_BLOCK, text="IR이 설명한다 [[b3]]."))])]),
                 cards=cards, bundle=["m1", "d1"])

    blocks = result["report"]["sections"][0]["blocks"]
    assert blocks[1]["filled"]["match"] == "영업이익은 전년보다 증가했다"
    assert result["report"]["basis"] == [{"cardId": "m1", "kind": "memo", "label": "SKT 영업이익", "usedInBody": False},
                                         {"cardId": "d1", "kind": "doc", "label": "SKT 4Q25 IR", "usedInBody": True}]


def test_pipeline_fails_when_loop_gives_no_draft():
    with pytest.raises(PipelineError, match=FAILED_MESSAGE):
        run(ScriptedLLM([Reply(content="글", tool_calls=[])] * 3))


def test_llm_error_becomes_report_failure():
    def broken(messages, tools, tool_choice):
        raise TimeoutError("openai")

    with pytest.raises(PipelineError, match=FAILED_MESSAGE):
        run(broken)  # type: ignore[arg-type]


def test_opinions_do_not_reach_llm():
    llm = ScriptedLLM([Reply(content=None, tool_calls=[call("list_bundle_cards", {})]),
                       Reply(content=None, tool_calls=[call(SUBMIT, draft(TABLE_BLOCK), 1)])])
    result = run(llm)

    assert result["report"]["opinions"][0]["opinion"]["label"] == "BUY"
    seen = "".join(str(m.get("content") or "") + json.dumps(m.get("tool_calls") or [], ensure_ascii=False)
                   for messages, _, _ in llm.seen for m in messages)
    assert "BUY" not in seen and "targetDirection" not in seen
    assert "요약 카드 글" not in seen and "왜 늘었나" in seen


def test_check_failure_reaches_llm_then_passes():
    bad = draft(TABLE_BLOCK, text="영업이익은 1,234억원 늘었다 [[b2]].")
    llm = ScriptedLLM([Reply(content=None, tool_calls=[call(SUBMIT, bad, 0)]),
                       Reply(content=None, tool_calls=[call(SUBMIT, draft(TABLE_BLOCK), 1)])])
    result = run(llm)

    assert result["meta"]["resubmits"] == 1
    back = [m for m in llm.seen[1][0] if m["role"] == "tool"][-1]["content"]
    assert "b1: 블록에 없는 숫자 1,234억원" in back


def test_unused_cards_go_to_appendix():
    bundle = bundle_of({"cards": CARDS}, BUNDLE, "SKT 영업이익")
    scope = Scope(bundle=bundle, cards={c["id"]: c for c in CARDS}, table_ids={SKT: "t1"}, doc_versions={"41": "d1"},
                  documents={"41": ALLOWED[0]},
                  lines={f"[{SKT}#r5c0]": {"cardId": "t1", "row": 5, "col": 0, "value": 10000.0, "unit": "억원",
                                           "label": "영업이익", "period": "2025Q4"}})
    sections = [{"heading": "h", "blocks": [{"id": "b3", "type": "quote", "cardId": "d1", "evidenceNo": 1}]}]

    appendix, basis, ai_cards = appendix_of(scope, sections)

    assert appendix == [{"cardId": "t1", "kind": "table", "label": "table",
                         "content": {"tableId": SKT, "cells": [{"label": "영업이익", "period": "2025Q4",
                                                               "value": 10000.0, "unit": "억원"}]}}]
    assert [(b["cardId"], b["usedInBody"]) for b in basis] == [("m1", False), ("t1", False), ("d1", True),
                                                                ("s1", False), ("v1", False)]
    assert ai_cards == [{"cardId": "s1", "kind": "summary", "runId": "30", "text": "요약 카드 글"},
                        {"cardId": "v1", "kind": "analyst_view", "runId": "31", "text": "BUY 의견 글"}]


def test_doc_and_news_appendix_content():
    cards = [*CARDS, card("n1", "doc", docId="news:0123456789abcdef", title="기사 제목")]
    bundle = bundle_of({"cards": cards}, [*BUNDLE, "n1"], "x")
    scope = Scope(bundle=bundle, cards={c["id"]: c for c in cards}, doc_versions={"41": "d1"},
                  documents={"41": ALLOWED[0]}, news_ids={"0123456789abcdef": "n1"})

    appendix, _, _ = appendix_of(scope, [])

    by_id = {a["cardId"]: a["content"] for a in appendix}
    assert by_id["d1"] == {"documentVersionId": "41", "title": "SKT 4Q25 IR", "publishedDate": "2026-02-10",
                           "summary": "카드 요약"}
    assert by_id["n1"] == {"articleId": "0123456789abcdef", "title": "기사 제목"}


class BlockingFakes(Fakes):
    """참고 의견이 `release`가 켜질 때까지 기다린다. 시작했으면 `started`를 켠다."""

    def __init__(self) -> None:
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def predict(self, inp: Any, lever_list: list[Lever]) -> list[Any]:
        self.started.set()
        assert self.release.wait(5), "LLM 루프가 참고 의견을 기다리지 않고 끝나야 한다"
        return super().predict(inp, lever_list)


def test_opinions_run_while_llm_loop_runs():
    fakes = BlockingFakes()

    def llm(messages, tools, tool_choice):
        # 참고 의견이 루프와 함께 돌면, LLM이 불리는 동안 이미 시작해 있다. 차례로 돌면 루프 뒤에야 시작한다
        assert fakes.started.wait(5), "참고 의견이 LLM 루프와 동시에 시작해야 한다"
        fakes.release.set()
        return Reply(content=None, tool_calls=[call(SUBMIT, draft(TABLE_BLOCK))])

    result = run(llm, fakes=fakes)  # type: ignore[arg-type]

    assert result["report"]["opinions"][0]["status"] == "OK"


def test_loop_failure_does_not_wait_for_opinions():
    fakes = BlockingFakes()

    def broken(messages, tools, tool_choice):
        raise TimeoutError("응답 없음")

    started = time.monotonic()
    with pytest.raises(PipelineError, match=FAILED_MESSAGE):
        run(broken, fakes=fakes)  # type: ignore[arg-type]
    fakes.release.set()

    assert time.monotonic() - started < 4

