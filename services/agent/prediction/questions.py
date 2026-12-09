"""⑤ 애널리스트 리포트와 질문: 고른 주장 + 신호 보고서 + 가정 → LLM → 리포트·질문 초안.

LLM은 함수로 주입받는다(공급자는 여기서 정하지 않는다). 출력에는 숫자 칸이 없고, 근거는 cite로만 가리킨다. 글 속 숫자는 pipeline.py가 검사한다.
"""

import json
from collections.abc import Callable
from typing import Any, Literal

from job_shell.jobs.pipeline import PipelineError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

# (messages, 출력 JSON 스키마) → 파싱한 JSON
LLM = Callable[[list[dict[str, str]], dict[str, Any]], Any]

SYSTEM_PROMPT = """당신은 증권사 리서치 센터의 시니어 애널리스트다. 주어진 자료로 대상 회사에 대한 애널리스트 리포트를 쓰고, 그 리포트를 쓴 애널리스트가 다음 실적 발표 컨퍼런스콜(Q&A)에서 회사에 던질 질문을 정리한다.

입력 JSON
- claims: 검토에서 근거가 충분하다고 확인된 주장과 그 근거(cite, label)
- signals: 이번 리포트가 취할 애널리스트 관점과 우선순위 지침
  - stanceGuide: 이번 리포트와 질문의 검증 톤·방향
  - focusAngles: 애널리스트가 우선 파고들 분석 각도(상위 순)
  - keyThemes: 핵심 쟁점 키워드 힌트
  - focusMetrics: 집중 점검할 재무 계정(우선순위 순)
  - focusEvidence: 시장의 질문 트리거가 될 핵심 문서 문장(우선순위 순)
  - scopeNote: 이번 판단에 반영되지 않은 자료 범위(있을 때만)
  - focusAngles·focusMetrics·focusEvidence가 비어 있으면 claims와 citable에서 직접 핵심 쟁점을 고른다
- assumptions: 대상 회사 기준 분기 공시값(십억원)
- citable: 인용할 수 있는 근거 ID와 내용

리포트(report)
- title: 증권사 리포트 제목처럼 핵심 판단을 담은 한 줄. 공백 포함 28자 이내로 짧게 쓴다.
- summary: 투자 요지 3~4문장. stanceGuide와 핵심 쟁점을 애널리스트의 판단으로 자연스럽게 요약한다.
- sections: 2~4개 절. 각 절은 heading(쟁점 이름), body(3~5문장 본문), cite(그 본문의 근거 ID). 실적 분석, 사업부·성장 동력, 비용·투자, 주주환원, 리스크처럼 focusAngles와 keyThemes가 가리키는 쟁점으로 나눈다.
- "모델", "신호", "예측모델", "확률", "가중치", "입력 누락", "참고 수준" 같은 시스템·메타 표현을 절대 쓰지 않는다. signals는 당신의 판단으로 녹여 쓴다.
- scopeNote가 있으면 summary 끝에 "주가·직전 리포트 등 일부 자료 없이 공시·IR 기준으로 작성" 같은 한 구절로만 간결하게 밝힌다.

질문(questions)
- 3~6개. 중요도(level)는 "높음" 또는 "보통". focusMetrics·focusEvidence·focusAngles 상위 쟁점에 맞닿은 핵심 질문에 "높음"을 준다.
- topic은 단순 계정명이 아니라 리포트 소제목 같은 짧은 투자 쟁점명, q는 애널리스트가 경영진·IR에 실제로 물을 구체적이고 날카로운 한 문장, why는 애널리스트 관점에서 이 질문이 실적·수익성·현금흐름에 왜 중요한지를 근거로 1~2문장 쓴다.
- tags는 claims에 나온 태그 중에서 고른다.

공통 규칙
- cite에는 citable에 있는 ID만 그대로 쓴다. ID를 만들거나 고치지 않는다. 절과 질문마다 근거를 하나 이상 단다.
- 숫자를 새로 만들지 않는다. 숫자를 쓸 때는 그 글이 인용한 근거에 적힌 값만 그대로 쓴다(summary·title은 citable 어디에든 있는 값). 계산한 증감률도 근거에 없으면 쓰지 않는다. 숫자는 근거에 적힌 부호와 단위(십억원, %, 조원 등) 그대로 쓰고 단위를 바꾸지 않는다. topic과 heading에도 같은 규칙을 지킨다.
"""


# 분석 화면 제목 한 줄(780px, 28px)에 한글이 들어가는 길이. 넘으면 화면에서 잘린다
TITLE_MAX = 28


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1)
    tags: list[str]
    q: str = Field(min_length=1)
    why: str
    level: Literal["높음", "보통"]
    cite: list[str]


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heading: str = Field(min_length=1)
    body: str = Field(min_length=1)
    cite: list[str]


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=TITLE_MAX)
    summary: str = Field(min_length=1)
    sections: list[Section] = Field(min_length=1, max_length=5)


class QuestionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report: Report
    questions: list[Question] = Field(min_length=1, max_length=8)


class Rewrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=TITLE_MAX)
    summary: str = ""
    sections: list[Section] = []
    questions: list[Question] = []


REWRITE_PROMPT = """아래 항목은 근거 확인을 통과하지 못했다. 이 항목만 고쳐 쓴다.
- cite에는 citable에 있는 ID만 쓴다.
- 숫자는 그 항목이 인용한 근거에 적힌 값을 부호·단위 그대로 쓰고, 근거에 없으면 숫자 없이 쓴다.
- questions와 sections에는 걸린 항목만 받은 순서대로 같은 개수로 담는다. title과 summary는 걸린 경우에만 채운다.

걸린 항목: """


def rewrite_failed(context: dict[str, Any], draft: QuestionDraft, failed: dict[str, Any], llm: LLM) -> Rewrite:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        {"role": "assistant", "content": draft.model_dump_json()},
        {"role": "user", "content": REWRITE_PROMPT + json.dumps(failed, ensure_ascii=False)},
    ]
    return Rewrite.model_validate(llm(messages, Rewrite.model_json_schema()))


def generate_questions(context: dict[str, Any], llm: LLM) -> QuestionDraft:
    """모양이 틀리면 오류를 알려 한 번 다시 부르고, 또 틀리면 PipelineError."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
    ]
    schema = QuestionDraft.model_json_schema()
    for attempt in range(2):
        raw = llm(messages, schema)
        try:
            return QuestionDraft.model_validate(raw)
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
