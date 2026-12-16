"""② 도구 호출 루프: LLM이 조회 도구를 여러 번 불러 자료를 찾고 읽은 뒤 마감 도구(submit_plan)로 배치안을 낸다.

- 상한: 조회 도구 호출 수(`max_calls`)와 시간(`deadline_seconds`). 닿으면 마감 도구만 부르게 강제한다.
  job-shell 작업 시간 제한(card_plan_timeout_seconds, 기본 300초) 안에 끝나도록 잡는다.
- LLM이 도구 없이 글만 내면 마감 도구를 부르라고 알린다. 강제한 뒤에도 마감하지 않으면 배치안 없이 끝낸다(None).
- 마감 도구의 인자 모양이 틀리면 이유를 알려 한 번 더 부르게 한다. 내용(ID·범위) 확인은 verify가 한다.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from card_plan.llm import ToolLLM
from card_plan.models import Plan
from card_plan.tools import SUBMIT, Toolbox

log = logging.getLogger(__name__)

MAX_CALLS = 40
DEADLINE_SECONDS = 200.0
MAX_NUDGES = 2
# 마감을 강제한 뒤 부를 수 있는 LLM 횟수(#983 리뷰). Claude 연결은 도구 강제를 auto로 보내므로 모델이 조회 도구를 계속 고를 수 있다.
# 이 안에 submit_plan을 받지 못하면 배치안 없이 끝낸다
MAX_FORCED_TURNS = 3
NUDGE = "조회를 마쳤으면 submit_plan을 불러 배치안을 내세요. 글로만 답하지 않습니다."
FORCE = "조회 상한에 닿았습니다. 지금까지 읽은 자료만으로 submit_plan을 불러 배치안을 내세요."


@dataclass(frozen=True)
class LoopResult:
    plan: Plan | None
    calls: int
    forced: bool  # 상한에 닿아 마감을 강제했는지


def run_loop(llm: ToolLLM, system: str, user: str, toolbox: Toolbox, *, max_calls: int = MAX_CALLS,
             deadline_seconds: float = DEADLINE_SECONDS, clock: Callable[[], float] = time.monotonic) -> LoopResult:
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    tools = toolbox.specs()
    started = clock()
    nudges = 0
    forced = False
    bad_submit = False
    forced_turns = 0
    while True:
        over = toolbox.ledger.calls >= max_calls or clock() - started >= deadline_seconds
        if over and not forced:
            forced = True
            messages.append({"role": "user", "content": FORCE})
        if forced and forced_turns >= MAX_FORCED_TURNS:
            log.info("카드 구성 루프가 마감 강제 뒤에도 제출하지 않아 끝났습니다(작업 %s)", toolbox.ctx.job_id)
            return LoopResult(None, toolbox.ledger.calls, forced)
        reply = llm(messages, tools, SUBMIT if forced else "auto")
        if forced:
            forced_turns += 1
        messages.append(reply.as_message())
        if not reply.tool_calls:
            if forced or nudges >= MAX_NUDGES:
                log.info("카드 구성 루프가 배치안 없이 끝났습니다(작업 %s, 조회 %d회)", toolbox.ctx.job_id, toolbox.ledger.calls)
                return LoopResult(None, toolbox.ledger.calls, forced)
            nudges += 1
            messages.append({"role": "user", "content": NUDGE})
            continue
        for call in reply.tool_calls:
            if call.name != SUBMIT:
                result = toolbox.run(call.name, call.arguments) if not forced else json.dumps(
                    {"error": "LIMIT", "message": "조회 상한에 닿았습니다. submit_plan만 부를 수 있습니다."}, ensure_ascii=False)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
                continue
            try:
                plan = Plan.model_validate(json.loads(call.arguments or "{}"))
            except (ValueError, ValidationError) as e:
                if bad_submit:
                    log.info("카드 구성 마감 인자가 두 번 틀렸습니다(작업 %s)", toolbox.ctx.job_id)
                    return LoopResult(None, toolbox.ledger.calls, forced)
                bad_submit = True
                reason = str(e)[:500]
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps({"error": "BAD_PLAN", "message": reason}, ensure_ascii=False)})
                continue
            return LoopResult(plan, toolbox.ledger.calls, forced)
