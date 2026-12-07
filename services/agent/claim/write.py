"""③ write: 고른 근거 줄·사실·메모와 사용자의 주장 방향으로 주장 초안을 쓴다(LLM 1회, 형식 오류 시 1회 재시도)."""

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
LLM_FAILED_MESSAGE = "주장을 만들지 못했습니다. 잠시 후 다시 시도해 주세요."

_LLM_LINE_KEYS = ("cite", "cardId", "source", "company", "label", "period", "value", "unit", "edited", "text", "basis")


class EvidencePoint(BaseModel):
    """뒷받침·반대 근거 하나. 문장(`text`)에는 cite를 넣지 않고 `cites`에 따로 적는다."""

    text: str = Field(min_length=1)
    cites: list[str] = Field(default_factory=list)


class ClaimDraft(BaseModel):
    """LLM이 반환하는 주장 초안(docs/ai/agent-claim.md 6장 ③)."""

    statement: str = Field(min_length=1, description="사용자 방향을 지킨 주장 한 문장")
    support: list[EvidencePoint] = Field(default_factory=list, description="주장을 뒷받침하는 근거")
    against: list[EvidencePoint] = Field(default_factory=list, description="고른 근거 중 주장과 반대되는 것")
    gaps: list[str] = Field(default_factory=list, description="고른 근거로 확인되지 않는 주장의 부분")
    body: str = Field(default="", description="보고서에 붙일 단락(Markdown, 문장 끝 cite)")


@cache
def load_system_prompt() -> tuple[str, str]:
    """system.md + write.md를 한 번만 읽고 내용 SHA-256 앞 12자 해시를 로그에 남긴다."""
    common = (PROMPT_DIR / "system.md").read_text(encoding="utf-8").strip()
    body = (PROMPT_DIR / "write.md").read_text(encoding="utf-8").strip()
    full = f"{common}\n\n{body}\n"
    digest = hashlib.sha256(full.encode("utf-8")).hexdigest()[:12]
    log.info("CLAIM 지침 로드 완료: sha256=%s", digest)
    return full, digest


def build_user_message(
    *,
    quarter: str | None,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    links: list[dict[str, Any]],
    user_prompt: str,
) -> str:
    """근거 JSON과 사용자의 주장 방향(<user_request>)을 분리해 사용자 메시지를 만든다."""
    evidence_payload = {
        "quarter": quarter,
        "lines": [{k: line.get(k) for k in _LLM_LINE_KEYS if line.get(k) is not None} for line in lines.values()],
        # 사실은 계산에 쓴 근거 cite를 모두 보인다. 사실의 숫자를 쓰려면 그 cite를 함께 달아야 한다(④ verify)
        "facts": [{"text": f["text"], "cites": f.get("inputs") or [f["cite"]]} for f in facts],
        "memos": memos,
        "links": links,
    }
    evidence_json = json.dumps(evidence_payload, ensure_ascii=False, default=str)
    return f"<evidence>\n{evidence_json}\n</evidence>\n\n<user_request>\n{user_prompt}\n</user_request>"


def write_claim(
    llm: LLM,
    *,
    quarter: str | None,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    links: list[dict[str, Any]],
    user_prompt: str,
) -> tuple[ClaimDraft, str]:
    """LLM을 호출해 (ClaimDraft, 지침 해시)를 돌려준다. 스키마 검증 실패 시 사유를 알려 1회 재시도한다."""
    system_text, digest = load_system_prompt()
    user_content = build_user_message(
        quarter=quarter,
        lines=lines,
        facts=facts,
        memos=memos,
        links=links,
        user_prompt=user_prompt,
    )
    messages: list[dict[str, str]] = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_content},
    ]
    schema = ClaimDraft.model_json_schema()

    for attempt in range(2):
        try:
            raw = llm(messages, schema)
        except Exception as e:
            # 공급자 어댑터(prediction.llm)는 자기 작업의 문구로 PipelineError를 낸다. 주장 만들기 문구로 바꾼다
            log.warning("CLAIM LLM 호출 실패: %s", type(e).__name__)
            raise PipelineError(LLM_FAILED_MESSAGE) from None

        try:
            return ClaimDraft.model_validate(raw), digest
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
