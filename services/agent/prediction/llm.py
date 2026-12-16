"""질문·리포트 LLM: OpenAI 연결과 env에서 공급자를 골라 만드는 함수(#983, Claude 연결은 llm_provider.claude).

`questions.LLM` 모양 `(messages, JSON 스키마) → 파싱한 JSON`을 만든다. 스키마 검증과 한 번 다시 부르기는
`questions.generate_questions`가 하고, 여기서는 호출·시간 제한·연결 재시도만 한다.
"""

import json
import logging
import os
import time
from collections.abc import Callable
from typing import Any

from job_shell.jobs.pipeline import PipelineError
from job_shell.metrics import record_llm

from prediction.llm_usage import record_call
from prediction.questions import LLM

log = logging.getLogger(__name__)

DEFAULT_MODEL = "gpt-6-luna"
# #273 때 응답이 120초를 넘긴 적이 있다. 작업 상한(10분) 안에서 한 번 더 시도할 수 있게 잡는다
DEFAULT_TIMEOUT_SECONDS = 150.0
LLM_FAILED = "질문을 만들지 못했습니다."


def llm_from_env() -> LLM:
    """LLM_PROVIDER의 키가 필요하다(#983). 모델·시간 제한은 PREDICTION_LLM_MODEL, PREDICTION_LLM_TIMEOUT_SECONDS로 바꾼다."""
    import llm_provider

    timeout = float(os.environ.get("PREDICTION_LLM_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT_SECONDS)
    provider = llm_provider.from_env("질문 생성", timeout)
    return provider.json_llm(llm_provider.model("PREDICTION_LLM_MODEL", openai_default=DEFAULT_MODEL))


def make_openai_llm(
    client: Any,
    model: str,
    on_call: Callable[[str, float, object | None], None] | None = None,
) -> LLM:
    def llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> Any:
        started = time.monotonic()
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                response_format={"type": "json_schema",
                                 "json_schema": {"name": "output", "schema": schema, "strict": False}},
            )
        except Exception as e:
            # 오류 원문에는 키 일부가 들어갈 수 있어(401) 종류와 상태 코드만 남긴다
            record_llm(model, started, failed=True)
            if on_call is not None:
                on_call(model, time.monotonic() - started, None)
            log.warning("LLM 호출 실패: %s status=%s", type(e).__name__, getattr(e, "status_code", None))
            raise PipelineError(LLM_FAILED) from None
        usage = getattr(resp, "usage", None)
        record_llm(model, started, usage)
        record_call(messages, usage)
        if on_call is not None:
            on_call(model, time.monotonic() - started, usage)
        content = resp.choices[0].message.content or ""
        try:
            return json.loads(content)
        except ValueError:
            # 모양이 틀린 출력은 generate_questions가 오류를 알려 한 번 다시 부른다
            return content

    llm.model = model
    return llm
