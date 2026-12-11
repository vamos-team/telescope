"""③ write: 고른 근거 줄·사실을 정해진 순서로 요약한 초안을 쓴다(LLM 1회, 형식 오류 시 1회 재시도).

사용자 지시는 받지 않는다(#660). 무엇을 어떤 순서로 쓸지는 지침(prompts/)이 정한다.
"""

from __future__ import annotations

import hashlib
import json
import logging
from functools import cache
from pathlib import Path
from typing import Any

from analysis import companies
from analysis.llm import LLM
from job_shell.jobs.pipeline import PipelineError
from pydantic import BaseModel, Field, ValidationError, field_validator

from summary.compute import line_period

log = logging.getLogger(__name__)

PROMPT_DIR = Path(__file__).parent / "prompts"
LLM_FAILED_MESSAGE = "요약을 만들지 못했습니다. 잠시 후 다시 시도해 주세요."

REWRITE_NOTE = (
    "코드 확인에서 `body`의 줄이 모두 빠졌습니다. 아래 이유를 보고 전체 JSON을 다시 쓰세요. "
    "줄마다 입력의 cite를 하나 이상 달고, 원인·판정·전망·권고 표현을 쓰지 마세요. "
    "숫자는 `lines`·`facts`에 적힌 값과 단위(억원, 소수 첫째 자리)를 한 글자도 바꾸지 말고 옮기고, "
    "그 숫자가 나온 cite를 빠짐없이 다세요. 증감·증감률·차이는 `facts`의 `cites`를 모두 답니다. "
    "숫자를 그대로 쓰기 어려우면 숫자 없이 방향만 쓰세요."
)

_LLM_LINE_KEYS = ("cite", "cardId", "source", "company", "label", "period", "value", "unit", "edited", "text", "basis")
# 본문은 회사별 문단을 이 순서로 쓴다(지침 1번). 근거 줄도 이 순서로 보여 같은 카드면 같은 구성이 나오게 한다
COMPANY_ORDER = {"SKT": 0, "KT": 1, "LGU+": 2}


class InsightDraft(BaseModel):
    """AI 해석 한 항목(#775). paragraph는 이 해석이 붙을 본문 문단 번호(0부터, 빈 줄로 나눈 순서)다."""

    text: str = Field(description="해석 1~2문장(존댓말 ~습니다/~입니다, 문장마다 끝에 cite)")
    paragraph: int | None = Field(default=None, description="이 해석이 가리키는 body 문단 번호(0부터)")


class SummaryDraft(BaseModel):
    """LLM이 반환하는 요약 초안(docs/ai/agent-summary.md 6장 ③). 제목은 코드가 만든다."""

    body: str = Field(default="", description="요약 본문(마크다운 기호 없는 개조식. 문단 사이는 빈 줄, 문단 안은 한 줄에 사실 하나, 줄마다 끝에 cite)")
    charts: list[str] = Field(default_factory=list, description="chartOptions에서 고른 차트 id(없으면 빈 목록, 최대 2개)")
    insights: list[InsightDraft] = Field(default_factory=list, description="AI 인사이트(0~3개, 항목마다 1~2문장 존댓말, 문장마다 끝에 cite)")

    @field_validator("insights", mode="before")
    @classmethod
    def _plain_text_items(cls, v: Any) -> Any:
        # 글만 낸 항목(예전 모양)은 문단 번호 없는 항목으로 받는다. 번호가 정수가 아니면 번호만 버린다(해석은 살린다)
        if not isinstance(v, list):
            return v
        out = []
        for item in v:
            if isinstance(item, str):
                item = {"text": item}
            elif isinstance(item, dict) and not (isinstance(item.get("paragraph"), int) and not isinstance(item.get("paragraph"), bool)):
                item = {**item, "paragraph": None}
            out.append(item)
        return out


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
    links: list[dict[str, Any]],
    chart_options: list[dict[str, Any]] | None = None,
    opinion_lines: dict[str, list[str]] | None = None,
) -> str:
    """근거 JSON(<evidence>)만으로 사용자 메시지를 만든다. 근거 줄은 묶음(공시·대시보드 → 업로드 문서 → IR → 잠정실적 → 뉴스,
    expand의 `order`) 안에서 회사 순서(SKT → KT → LGU+ → 그 밖)로, 문서·뉴스는 같은 회사면 발행일 순으로 둔다."""
    ordered = sorted(lines.values(), key=lambda ln: (
        ln.get("order", 0), COMPANY_ORDER.get(ln.get("company"), len(COMPANY_ORDER)),
        ln.get("publishedDate") if ln.get("order", 0) >= 2 else ""))
    evidence_payload = {
        "quarter": quarter,
        # 기간은 사용자에게 보일 표기(2025년 4분기, 2025년, 3분기 누적, 4분기 말)로 넘긴다. 연간·분기를 LLM이 구분하게 한다
        "lines": [{k: line_period(line) if k == "period" else line.get(k) for k in _LLM_LINE_KEYS if line.get(k) is not None}
                  for line in ordered],
        # 사실은 계산에 쓴 근거 cite를 모두 보인다. 사실의 숫자를 쓰려면 그 cite를 함께 달아야 한다(④ verify)
        "facts": [{"text": f["text"], "cites": f.get("inputs") or [f["cite"]]} for f in facts],
        "links": links,
    }
    if chart_options:
        # 차트 값은 보이지 않는다. LLM은 id만 고르고 숫자는 build_chart가 계산한다
        evidence_payload["chartOptions"] = [{"id": o["id"], "name": o["name"]} for o in chart_options]
    if opinion_lines:
        # 문서·기사가 든 원인 설명·전망 문장. 본문에는 쓰지 않고 인사이트에만 쓴다(지침)
        evidence_payload["opinionLines"] = [{"cite": c, "text": t} for c, ts in opinion_lines.items() for t in ts]
    evidence_json = json.dumps(evidence_payload, ensure_ascii=False, default=str)
    return f"<evidence>\n{evidence_json}\n</evidence>"


def write_summary(
    llm: LLM,
    *,
    quarter: str | None,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    links: list[dict[str, Any]],
    chart_options: list[dict[str, Any]] | None = None,
    opinion_lines: dict[str, list[str]] | None = None,
    rewrite_of: tuple[SummaryDraft, list[str]] | None = None,
) -> tuple[SummaryDraft, str]:
    """LLM을 호출해 (SummaryDraft, 지침 해시)를 돌려준다. 스키마 검증 실패 시 사유를 알려 1회 재시도한다."""
    system_text, digest = load_system_prompt()
    system_text = companies.fill_industry(system_text)  # 업종 자리(#917). 해시는 파일 내용 그대로다
    user_content = build_user_message(
        quarter=quarter,
        lines=lines,
        facts=facts,
        links=links,
        chart_options=chart_options,
        opinion_lines=opinion_lines,
    )
    messages: list[dict[str, str]] = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_content},
    ]
    if rewrite_of is not None:
        # 확인에서 본문 문장이 모두 빠진 초안을 한 번 다시 쓰게 한다. 형식 오류 재시도는 하지 않는다(호출 수 상한)
        previous, notes = rewrite_of
        messages += [
            {"role": "assistant", "content": previous.model_dump_json()},
            {"role": "user", "content": REWRITE_NOTE + "\n" + "\n".join(f"- {n}" for n in notes[:10])},
        ]
    schema = SummaryDraft.model_json_schema()

    for attempt in range(1 if rewrite_of is not None else 2):
        try:
            raw = llm(messages, schema)
        except Exception as e:
            # 공급자 어댑터(prediction.llm)는 자기 작업의 문구로 PipelineError를 낸다. 요약 문구로 바꾼다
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
            if attempt == 1 or rewrite_of is not None:
                break
            messages = [
                *messages,
                {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False, default=str)},
                {"role": "user", "content": f"출력이 지침과 맞지 않습니다: {reason}. 지침의 출력 형식에 맞춰 다시 쓰세요."},
            ]

    raise PipelineError(LLM_FAILED_MESSAGE)
