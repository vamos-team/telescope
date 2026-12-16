"""보고서 도구 호출 반복(docs/ai/agent-report.md 6.4).

LLM이 묶음 자료를 도구로 읽고 `submit_report`로 초안을 낸다. 초안은 `check`(블록 채우기와 확인)를 거친다.
틀린 곳이 있으면 `{"error": "CHECK_FAILED", "problems": [...]}`를 돌려주고 다시 받는다(`max_resubmits`까지).
상한(조회 호출 수·시간)에 닿으면 제출만 하게 강제한다. 글만 내면 두 번까지 제출을 재촉한다.
`card_plan/loop.py`와 같은 틀이고, 그 파일은 고치지 않는다.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from card_plan.llm import ToolLLM
from report.tools import SUBMIT, ReportToolbox

log = logging.getLogger(__name__)

MAX_CALLS = 30
DEADLINE_SECONDS = 200.0
MAX_RESUBMITS = 2
MAX_NUDGES = 2
# 마감을 강제한 뒤 부를 수 있는 LLM 횟수(#983 리뷰). 카드 구성 루프와 같다. 이 안에 통과한 제출이 없으면 보고서 없이 끝낸다
MAX_FORCED_TURNS = 3
CHECK_FAILED = "CHECK_FAILED"
NUDGE = "자료를 다 읽었으면 submit_report를 불러 보고서를 내세요. 글로만 답하지 않습니다."
FORCE = "조회 상한에 닿았습니다. 지금까지 읽은 자료만으로 submit_report를 불러 보고서를 내세요."
LIMIT = {"error": "LIMIT", "message": "조회 상한에 닿았습니다. submit_report만 부를 수 있습니다."}


class DraftSection(BaseModel):
    heading: str
    blocks: list[dict[str, Any]]


class Draft(BaseModel):
    """LLM이 낸 초안. 블록 칸은 계약 2.21의 "LLM이 넣는 칸"이고 숫자 칸(`filled`)은 코드가 채운다."""

    title: str = Field(min_length=1)
    lead: str
    sections: list[DraftSection] = Field(min_length=1)
    notes: list[str] = []


Check = Callable[[Draft], list[str]]


@dataclass(frozen=True)
class LoopResult:
    draft: Draft | None
    calls: int
    forced: bool
    resubmits: int


def run_report_loop(llm: ToolLLM, system: str, user: str, toolbox: ReportToolbox, check: Check, *,
                    max_calls: int = MAX_CALLS, deadline_seconds: float = DEADLINE_SECONDS,
                    max_resubmits: int = MAX_RESUBMITS, clock: Callable[[], float] = time.monotonic) -> LoopResult:
    """초안이 확인을 통과하면 그 초안을, 끝내 통과하지 못하거나 제출하지 않으면 `draft=None`을 돌려준다."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    tools = toolbox.specs()
    started = clock()
    nudges = resubmits = forced_turns = 0
    forced = False

    def done(draft: Draft | None) -> LoopResult:
        return LoopResult(draft, toolbox.calls, forced, resubmits)

    while True:
        over = toolbox.calls >= max_calls or clock() - started >= deadline_seconds
        if over and not forced:
            forced = True
            messages.append({"role": "user", "content": FORCE})
        if forced and forced_turns >= MAX_FORCED_TURNS:
            log.info("보고서 루프가 마감 강제 뒤에도 제출하지 않아 끝났습니다(작업 %s)", toolbox.ctx.job_id)
            return done(None)
        reply = llm(messages, tools, SUBMIT if forced else "auto")
        if forced:
            forced_turns += 1
        messages.append(reply.as_message())
        if not reply.tool_calls:
            if nudges >= MAX_NUDGES:
                log.info("보고서 루프가 제출 없이 끝났습니다(작업 %s, 조회 %d회)", toolbox.ctx.job_id, toolbox.calls)
                return done(None)
            nudges += 1
            messages.append({"role": "user", "content": NUDGE})
            continue
        for call in reply.tool_calls:
            if call.name != SUBMIT:
                result = json.dumps(LIMIT, ensure_ascii=False) if forced else toolbox.run(call.name, call.arguments)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
                continue
            try:
                draft = Draft.model_validate(json.loads(call.arguments or "{}"))
                problems = check(draft)
            except (ValueError, ValidationError) as e:
                draft, problems = None, [f"제출 모양이 맞지 않습니다: {str(e)[:500]}"]
            if not problems:
                return done(draft)
            if resubmits >= max_resubmits:
                log.info("보고서 초안이 %d번 다시 내도 확인을 통과하지 못했습니다(작업 %s)", resubmits, toolbox.ctx.job_id)
                return done(None)
            resubmits += 1
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps({"error": CHECK_FAILED, "problems": problems}, ensure_ascii=False)})
