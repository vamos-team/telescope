"""③ write: 고른 근거 줄·사실·메모와 사용자 프롬프트로 정리 글을 쓴다(LLM 1회, 형식 오류 시 1회 재시도)."""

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
LLM_FAILED_MESSAGE = "정리 글을 만들지 못했습니다. 잠시 후 다시 시도해 주세요."

_LLM_LINE_KEYS = ("cite", "cardId", "source", "company", "label", "period", "value", "unit", "edited", "text", "basis")


class SummaryDraft(BaseModel):
    """LLM이 반환하는 정리 글 초안."""

    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    usedCites: list[str] = Field(default_factory=list)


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
    user_prompt: str,
) -> str:
    """근거 JSON과 사용자 프롬프트(<user_request>)를 분리해 사용자 메시지를 만든다."""
    evidence_payload = {
        "quarter": quarter,
        "lines": [{k: line.get(k) for k in _LLM_LINE_KEYS if line.get(k) is not None} for line in lines.values()],
        "facts": [{"text": f["text"], "cite": f["cite"]} for f in facts],
        "memos": memos,
        "links": links,
    }
    evidence_json = json.dumps(evidence_payload, ensure_ascii=False, default=str)
    return f"<evidence>\n{evidence_json}\n</evidence>\n\n<user_request>\n{user_prompt}\n</user_request>"


def write_summary(
    llm: LLM,
    *,
    quarter: str | None,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    links: list[dict[str, Any]],
    user_prompt: str,
) -> SummaryDraft:
    """LLM을 호출해 SummaryDraft를 생성한다. 스키마 검증 실패 시 사유를 알려 1회 재시도한다."""
    system_text, _ = load_system_prompt()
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
    schema = SummaryDraft.model_json_schema()

    for attempt in range(2):
        try:
            raw = llm(messages, schema)
        except PipelineError:
            raise
        except Exception as e:
            log.warning("SUMMARY LLM 호출 실패: %s", type(e).__name__)
            raise PipelineError(LLM_FAILED_MESSAGE) from None

        try:
            return SummaryDraft.model_validate(raw)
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
