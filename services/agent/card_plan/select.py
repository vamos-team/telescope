"""③ 카드 고르기: LLM이 카드 후보 중 문장과 관련된 것을 고르고 이유를 쓴다(설계 6장 ③).

LLM에는 후보의 ID·종류·제목·짧은 내용·발행일만 보낸다. 카드 필드(표 ID, 문서 번호 등)는 보내지 않는다.
뉴스는 고를 수 없고 이유를 쓸 때 참고만 한다.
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
    cards = [_view(c) for c in candidates if c.kind != "news"]
    if not cards:
        return []
    news = [_view(c) for c in candidates if c.kind == "news"]
    return call_json(llm, "select", {"prompt": prompt, "candidates": cards, "news": news}, Picks, FAIL).picks
