"""⑤ 질문 문장: 고른 주장 + 신호 보고서 + 가정 → LLM → 질문 초안.

LLM은 함수로 주입받는다(공급자는 여기서 정하지 않는다). 출력에는 숫자 칸이 없고, 근거는 cite로만 가리킨다.
"""

import json
from collections.abc import Callable
from typing import Any, Literal

from job_shell.jobs.pipeline import PipelineError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

# (messages, 출력 JSON 스키마) → 파싱한 JSON
LLM = Callable[[list[dict[str, str]], dict[str, Any]], Any]

SYSTEM_PROMPT = """당신은 증권사 애널리스트가 다음 리포트나 실적 발표에서 회사에 던질 질문을 예측한다.

입력 JSON
- claims: 검토에서 근거가 충분하다고 확인된 주장과 그 근거(cite, label)
- signals: 예측모델 신호. evidenceTypes(애널리스트가 다룰 근거 종류), agenda(의제 키워드), focusCells·focusChunks(모델이 주목한 재무 칸과 문장), opinion·targetDirection·surprise, missingInputs·warnings(모델에 들어가지 못한 입력)
- assumptions: 대상 회사 기준 분기 공시값(십억원)
- citable: 인용할 수 있는 근거 ID와 내용

규칙
- 질문은 3~6개. 중요도(level)는 "높음" 또는 "보통".
- cite에는 citable에 있는 ID만 그대로 쓴다. ID를 만들거나 고치지 않는다. 질문마다 근거를 하나 이상 단다.
- q와 why에 숫자를 새로 쓰지 않는다. 숫자가 필요하면 인용한 근거에 적힌 값만 그대로 쓴다. 모델 신호의 확률·가중치는 글에 쓰지 않는다.
- missingInputs나 warnings가 있으면 모델 신호만으로 단정하지 않는다.
- tags는 claims에 나온 태그 중에서 고른다.
- topic은 짧은 쟁점 이름, q는 애널리스트가 실제로 물을 한 문장, why는 그 질문이 나올 이유를 근거와 신호로 1~2문장.
"""


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1)
    tags: list[str]
    q: str = Field(min_length=1)
    why: str
    level: Literal["높음", "보통"]
    cite: list[str]


class QuestionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[Question] = Field(min_length=1, max_length=8)


def generate_questions(context: dict[str, Any], llm: LLM) -> list[Question]:
    """모양이 틀리면 오류를 알려 한 번 다시 부르고, 또 틀리면 PipelineError."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
    ]
    schema = QuestionDraft.model_json_schema()
    for attempt in range(2):
        raw = llm(messages, schema)
        try:
            return QuestionDraft.model_validate(raw).questions
        except ValidationError as e:
            if attempt == 1:
                break
            errors = [{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()[:5]]
            messages = [
                *messages,
                {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False, default=str)},
                {"role": "user", "content": f"출력이 스키마와 맞지 않습니다: {json.dumps(errors, ensure_ascii=False, default=str)}. 스키마에 맞춰 다시 쓰세요."},
            ]
    raise PipelineError("질문을 만들지 못했습니다.")
