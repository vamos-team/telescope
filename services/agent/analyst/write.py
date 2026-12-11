"""④ 요약 LLM. docs/ai/agent-analyst-view.md 5장."""

from __future__ import annotations

import hashlib
import json
import logging
from functools import cache
from pathlib import Path
from typing import Any

from analysis import companies
from analysis.llm import LLM
from pydantic import BaseModel, Field, ValidationError

log = logging.getLogger(__name__)

PROMPT = Path(__file__).parent / "prompts" / "system.md"
OPINION_WORDS = {"BUY": "매수", "HOLD": "중립", "SELL": "매도"}
DIRECTION_WORDS = {"UP": "상향", "KEEP": "유지", "DOWN": "하향"}
EVIDENCE_KEYS = ("cite", "company", "source", "publishedDate", "text")
REWRITE_NOTE = (
    "코드 확인에서 근거 cite를 단 문장이 하나도 남지 않았습니다. 아래 이유를 보고 전체 JSON을 다시 쓰세요. "
    "사실 문장 끝에 입력의 cite를 달고, 숫자는 근거 줄의 값을 그대로 옮기고, 모델 용어를 쓰지 마세요."
)


class AnalystDraft(BaseModel):
    title: str = Field(default="", description="28자 이하, 숫자·cite 없는 제목")
    body: str = Field(default="", description="마크다운 없는 문단. 사실 문장 끝에 cite")


class WriteFailed(Exception):
    pass


@cache
def load_prompt() -> tuple[str, str]:
    text = PROMPT.read_text(encoding="utf-8").strip() + "\n"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    log.info("ANALYST 지침 로드 완료: sha256=%s", digest)
    return text, digest


def build_user_message(company: str, sig: dict[str, Any], evidence: dict[str, dict[str, Any]]) -> str:
    payload = {
        "company": company,
        "opinion": OPINION_WORDS[sig["opinion"]["label"]],
        "targetDirection": DIRECTION_WORDS[sig["targetDirection"]["label"]],
        "agenda": [a["keyword"] for a in sig["agenda"]],
        "evidenceTypes": [t["name"] for t in sig["evidenceTypes"]],
        "angles": {a["name"]: a["agenda"] for a in sig["angles"] if a["agenda"]},
        "evidence": [{k: line.get(k) for k in EVIDENCE_KEYS if line.get(k) is not None} for line in evidence.values()],
    }
    return f"<input>\n{json.dumps(payload, ensure_ascii=False, default=str)}\n</input>"


def write_draft(
    llm: LLM,
    company: str,
    sig: dict[str, Any],
    evidence: dict[str, dict[str, Any]],
    rewrite_of: tuple[AnalystDraft, list[str]] | None = None,
) -> tuple[AnalystDraft, str]:
    system, digest = load_prompt()
    system = companies.fill_industry(system)  # 업종 자리(#917). 해시는 파일 내용 그대로다
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": build_user_message(company, sig, evidence)}]
    if rewrite_of is not None:
        previous, notes = rewrite_of
        messages += [{"role": "assistant", "content": previous.model_dump_json()},
                     {"role": "user", "content": REWRITE_NOTE + "\n" + "\n".join(f"- {n}" for n in notes[:10])}]
    schema = AnalystDraft.model_json_schema()
    for attempt in range(1 if rewrite_of is not None else 2):
        try:
            raw = llm(messages, schema)
        except Exception as e:
            log.warning("ANALYST LLM 호출 실패: %s", type(e).__name__)
            raise WriteFailed from None
        try:
            return AnalystDraft.model_validate(raw), digest
        except ValidationError as e:
            if attempt == 1 or rewrite_of is not None:
                break
            reason = json.dumps([{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()[:5]], ensure_ascii=False)
            messages += [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False, default=str)},
                         {"role": "user", "content": f"출력이 지침과 맞지 않습니다: {reason}. 형식에 맞춰 다시 쓰세요."}]
    raise WriteFailed
