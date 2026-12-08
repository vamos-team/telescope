"""③ 카드 고르기: LLM이 카드 후보 중 문장과 관련된 것을 고르고 이유를 쓴다(설계 6장 ③).

LLM에는 후보의 ID·종류·제목·짧은 내용·발행일만 보낸다. 카드 필드(표 ID, 문서 번호, 기사 ID 등)는 보내지 않는다.
뉴스도 다른 후보와 같이 카드로 고를 수 있다(#611).
"""

from __future__ import annotations

from card_plan.llm import LLM, call_json
from card_plan.models import Candidate, Pick, Picks

FAIL = "관련 카드를 고르지 못했습니다."
SNIPPET = 300


def _view(c: Candidate) -> dict[str, str]:
    return {"id": c.id, "kind": c.kind, "title": c.title, "snippet": c.snippet[:SNIPPET],
            "published_date": c.published_date.isoformat()}


def select(llm: LLM, prompt: str, candidates: list[Candidate]) -> list[Pick]:
    """후보 중 문장과 관련된 것을 LLM이 고른다. 후보가 없으면 LLM을 부르지 않는다."""
    if not candidates:
        return []
    cards = [_view(c) for c in candidates]
    return call_json(llm, "select", {"prompt": prompt, "candidates": cards}, Picks, FAIL).picks
