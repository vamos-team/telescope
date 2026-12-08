"""④ 배치안 만들기와 확인: 고른 후보를 backend 계약(card-plan.md 7.2) 모양의 카드·연결로 바꾼다(설계 6장 ④).

카드 필드는 후보에서 코드가 만든다. LLM 글은 reason에만 들어간다. 연결에는 memo를 넣지 않는다(설계 9장 N2):
선 메모는 사용자 글로 저장되고 검토 에이전트가 사용자 주장으로 읽기 때문이다.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from card_plan.models import Candidate, Pick

PICK_LIMITS = {"table": 4, "dash": 3, "doc": 3, "news": 3}
REASON_CHARS = 100
EMPTY = "문장과 관련된 공시 표·문서를 찾지 못했습니다."
# 캔버스 카드 종류 → 자료를 가리키는 필드(같은 자료인지 견줄 때)
_CANVAS_FIELD = {"table": "tableId", "dash": "panel", "doc": "docId"}
NEWS_DOC_PREFIX = "news:"


def _existing(canvas: dict[str, Any] | None) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for card in (canvas or {}).get("cards") or []:
        if not isinstance(card, dict) or card.get("kind") not in _CANVAS_FIELD:
            continue
        value = card.get(_CANVAS_FIELD[card["kind"]])
        if isinstance(value, str) and value:
            out.add((card["kind"], value))
    return out


def _canvas_key(cand: Candidate) -> tuple[str, str]:
    """후보가 캔버스에 올라가면 갖는 (카드 종류, 자료 필드). 뉴스는 문서 카드(docId=news:{articleId})로 올라간다."""
    if cand.kind == "news":
        return "doc", NEWS_DOC_PREFIX + cand.fields["articleId"]
    if cand.kind == "doc":
        return "doc", cand.fields["documentId"]
    return cand.kind, cand.fields[_CANVAS_FIELD[cand.kind]]


def _card(key: str, cand: Candidate, reason: str) -> dict[str, Any]:
    """배치안 카드. 뉴스는 research가 기준 시점을 다시 확인하도록 발행일을 싣는다(research는 저장하지 않는다)."""
    card = {"key": key, "kind": cand.kind, **cand.fields, "reason": reason}
    if cand.kind == "news":
        card["publishedDate"] = cand.published_date.isoformat()
    return card


def _statement(table_id: str) -> str:
    return table_id.split(":", 1)[-1]


def build(candidates: list[Candidate], picks: list[Pick], canvas: dict[str, Any] | None, as_of: date,
          warnings: list[str]) -> dict[str, Any]:
    by_id = {c.id: c for c in candidates if c.kind in PICK_LIMITS}
    existing = _existing(canvas)
    dropped = skipped = 0
    seen: set[str] = set()
    counts = dict.fromkeys(PICK_LIMITS, 0)
    chosen: list[tuple[Candidate, str]] = []
    for p in picks:
        cand = by_id.get(p.id)
        if cand is None:
            dropped += 1
            continue
        if p.id in seen or cand.published_date > as_of:
            continue
        seen.add(p.id)
        if _canvas_key(cand) in existing:
            skipped += 1
            continue
        if counts[cand.kind] >= PICK_LIMITS[cand.kind]:
            continue
        counts[cand.kind] += 1
        chosen.append((cand, p.reason.strip()[:REASON_CHARS]))

    cards: list[dict[str, Any]] = []
    keyed: list[tuple[str, Candidate]] = []
    for i, (cand, reason) in enumerate(chosen, start=1):
        key = f"p{i}"
        cards.append(_card(key, cand, reason))
        keyed.append((key, cand))

    # 비교 카드: 같은 회사·같은 표 코드의 표 카드가 2장 이상이면 하나
    groups: dict[tuple[str | None, str], list[tuple[str, Candidate]]] = {}
    for key, cand in keyed:
        if cand.kind == "table":
            groups.setdefault((cand.company, _statement(cand.fields["tableId"])), []).append((key, cand))
    compare_of: dict[str | None, str] = {}
    for (company, _), members in groups.items():
        if len(members) < 2:
            continue
        key = f"p{len(cards) + 1}"
        periods = ", ".join(c.period or "" for _, c in members)
        cards.append({"key": key, "kind": "compare", "sources": [k for k, _ in members],
                      "reason": f"{company} {periods} 비교"})
        compare_of.setdefault(company, key)

    # 연결: 문서 → 같은 회사의 비교 카드, 없으면 같은 회사의 첫 표 카드
    first_table: dict[str | None, str] = {}
    for key, cand in keyed:
        if cand.kind == "table":
            first_table.setdefault(cand.company, key)
    links = []
    for key, cand in keyed:
        if cand.kind != "doc":
            continue
        target = compare_of.get(cand.company) or first_table.get(cand.company)
        if target:
            links.append({"source": key, "target": target})

    out_warnings = list(warnings)
    if not cards:
        out_warnings.append(EMPTY)
    return {"cards": cards, "links": links,
            "meta": {"warnings": out_warnings, "droppedPicks": dropped, "skippedExisting": skipped}}
