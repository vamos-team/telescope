"""③ write: 고른 근거 줄·사실·메모를 사용자 지시에 맞춰 정리한 초안을 쓴다(LLM 1회, 형식 오류 시 1회 재시도)."""

from __future__ import annotations

import hashlib
import json
import logging
from functools import cache
from pathlib import Path
from typing import Any

from analysis.llm import LLM
from job_shell.jobs.pipeline import PipelineError
from pydantic import BaseModel, Field, ValidationError

log = logging.getLogger(__name__)

PROMPT_DIR = Path(__file__).parent / "prompts"
LLM_FAILED_MESSAGE = "정리를 만들지 못했습니다. 잠시 후 다시 시도해 주세요."

_LLM_LINE_KEYS = ("cite", "cardId", "source", "company", "label", "period", "value", "unit", "edited", "text", "basis")


class EvidencePoint(BaseModel):
    """주장 하나. 문장(`text`)에는 cite를 넣지 않고 `cites`에 따로 적는다."""

    text: str = Field(min_length=1)
    cites: list[str] = Field(default_factory=list)


class ChartPick(BaseModel):
    """LLM이 고른 차트. `id`는 입력 `chartOptions`의 값이어야 한다(아니면 코드가 버린다)."""

    id: str = Field(min_length=1)
    claims: list[int] = Field(default_factory=list, description="이 차트가 뒷받침하는 주장의 순번(0부터)")


class SummaryDraft(BaseModel):
    """LLM이 반환하는 정리 초안(docs/ai/agent-summary.md 6장 ③)."""

    title: str = Field(default="", description="카드 머리에 들어갈 짧은 제목(24자 이하, 숫자 금액·cite·마크다운 없음)")
    claims: list[EvidencePoint] = Field(default_factory=list, description="고른 근거로 말할 수 있는 주장 목록")
    gaps: list[str] = Field(default_factory=list, description="지시가 바랐지만 고른 근거로 확인되지 않는 부분")
    body: str = Field(default="", description="정리 본문(마크다운 기호 없는 문단, 문단 사이는 빈 줄, 사실 문장 끝 cite)")
    charts: list[ChartPick] = Field(default_factory=list, description="chartOptions에서 고른 차트(없으면 빈 목록, 최대 2개)")


@cache
def load_system_prompt() -> tuple[str, str]:
    """system.md + write.md를 한 번만 읽고 내용 SHA-256 앞 12자 해시를 로그에 남긴다."""
    common = (PROMPT_DIR / "system.md").read_text(encoding="utf-8").strip()
    body = (PROMPT_DIR / "write.md").read_text(encoding="utf-8").strip()
    full = f"{common}\n\n{body}\n"
    digest = hashlib.sha256(full.encode("utf-8")).hexdigest()[:12]
    log.info("SUMMARY 지침 로드 완료: sha256=%s", digest)
    return full, digest


def build_user_message(
    *,
    quarter: str | None,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    links: list[dict[str, Any]],
    instruction: str,
    chart_options: list[dict[str, Any]] | None = None,
) -> str:
    """근거 JSON과 사용자 지시(<user_request>)를 분리해 사용자 메시지를 만든다."""
    evidence_payload = {
        "quarter": quarter,
        "lines": [{k: line.get(k) for k in _LLM_LINE_KEYS if line.get(k) is not None} for line in lines.values()],
        # 사실은 계산에 쓴 근거 cite를 모두 보인다. 사실의 숫자를 쓰려면 그 cite를 함께 달아야 한다(④ verify)
        "facts": [{"text": f["text"], "cites": f.get("inputs") or [f["cite"]]} for f in facts],
        "memos": memos,
        "links": links,
    }
    if chart_options:
        # 차트 값은 보이지 않는다. LLM은 id만 고르고 숫자는 build_chart가 계산한다
        evidence_payload["chartOptions"] = [{"id": o["id"], "name": o["name"]} for o in chart_options]
    evidence_json = json.dumps(evidence_payload, ensure_ascii=False, default=str)
    return f"<evidence>\n{evidence_json}\n</evidence>\n\n<user_request>\n{instruction}\n</user_request>"


def write_summary(
    llm: LLM,
    *,
    quarter: str | None,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    links: list[dict[str, Any]],
    instruction: str,
    chart_options: list[dict[str, Any]] | None = None,
) -> tuple[SummaryDraft, str]:
    """LLM을 호출해 (SummaryDraft, 지침 해시)를 돌려준다. 스키마 검증 실패 시 사유를 알려 1회 재시도한다."""
    system_text, digest = load_system_prompt()
    user_content = build_user_message(
        quarter=quarter,
        lines=lines,
        facts=facts,
        memos=memos,
        links=links,
        instruction=instruction,
        chart_options=chart_options,
    )
    messages: list[dict[str, str]] = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_content},
    ]
    schema = SummaryDraft.model_json_schema()

    for attempt in range(2):
        try:
            raw = llm(messages, schema)
        except Exception as e:
            # 공급자 어댑터(prediction.llm)는 자기 작업의 문구로 PipelineError를 낸다. 정리 문구로 바꾼다
            log.warning("SUMMARY LLM 호출 실패: %s", type(e).__name__)
            raise PipelineError(LLM_FAILED_MESSAGE) from None

        try:
            return SummaryDraft.model_validate(raw), digest
        except ValidationError as e:
            reason = json.dumps(
                [{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()[:5]],
                ensure_ascii=False,
                default=str,
            )
            if attempt == 1:
                break
            messages = [
                *messages,
                {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False, default=str)},
                {"role": "user", "content": f"출력이 지침과 맞지 않습니다: {reason}. 지침의 출력 형식에 맞춰 다시 쓰세요."},
            ]

    raise PipelineError(LLM_FAILED_MESSAGE)
