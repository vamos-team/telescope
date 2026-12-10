"""보고서 부록·바탕 묶음·AI 카드(docs/ai/agent-report.md 5.4, ai-contract 2.21).

- `appendix`: 본문 근거 블록이 한 번도 쓰지 않은 근거 카드. 에이전트의 글 없이 카드 내용만 싣는다.
- `basis`: 묶음의 모든 카드와, 본문 근거 블록이 그 카드를 썼는지(`usedInBody`).
- `aiCards`: 묶음의 요약·애널리스트 카드. 글은 스냅샷 그대로이고 LLM에는 주지 않았다.
"""

from __future__ import annotations

from typing import Any

from report.bundles import AI_KINDS, EVIDENCE_KINDS
from report.scope import Scope, card_label

RUN_ID_KEYS = {"summary": "summaryRunId", "analyst_view": "analystViewRunId"}


def used_card_ids(scope: Scope, sections: list[dict[str, Any]]) -> set[str]:
    """본문 근거 블록이 쓴 카드. 차트 블록은 그 차트 점의 근거 줄(cite)이 가리키는 카드를 쓴 것으로 본다."""
    used: set[str] = set()
    for b in (b for s in sections for b in s.get("blocks") or []):
        kind = b.get("type")
        if kind in ("table", "quote") and b.get("cardId"):
            used.add(str(b["cardId"]))
        elif kind == "calc":
            used.update(str(i.get("cardId")) for i in b.get("inputs") or [])
        elif kind == "chart":
            for cite in (b.get("filled") or {}).get("cites") or []:
                line = scope.lines.get(cite)
                if line and line.get("cardId"):
                    used.add(str(line["cardId"]))
    return used


def _cells(scope: Scope, card_ids: set[str]) -> list[dict[str, Any]]:
    return [{"label": ln.get("label"), "period": ln.get("period"), "value": ln.get("value"), "unit": ln.get("unit")}
            for ln in scope.lines.values() if ln.get("cardId") in card_ids]


def _content(scope: Scope, card: dict[str, Any], name: str) -> dict[str, Any]:
    cid, kind = str(card["id"]), card.get("kind")
    sources = [s for s in card.get("sources") or [] if isinstance(s, str)]
    if kind == "table":
        return {"tableId": card.get("tableId"), "cells": _cells(scope, {cid})}
    if kind in ("compare", "chart"):
        return {"sources": sources, "cells": _cells(scope, {cid, *sources})}
    if kind == "dash":
        return {"panel": scope.panels.get(cid), "cells": _cells(scope, {cid})}
    article = next((a for a, c in scope.news_ids.items() if c == cid), None)
    if article is not None:
        return {"articleId": article, "title": card.get("title") or (name if name != card_label(card) else None)}
    version = next((v for v, c in scope.doc_versions.items() if c == cid), None)
    doc = scope.documents.get(version or "", {})
    out = {"title": card.get("title"), "publishedDate": doc.get("published_date") or card.get("date"),
           "summary": card.get("summary")}
    return {"documentVersionId": version, **out} if version is not None else out


def appendix_of(scope: Scope, sections: list[dict[str, Any]],
                names: dict[str, str] | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """(appendix, basis, aiCards). 차례는 묶음 카드 차례다. names: 카드 이름표(`names.card_names`), 없으면 `card_label`."""
    used = used_card_ids(scope, sections)
    appendix: list[dict[str, Any]] = []
    basis: list[dict[str, Any]] = []
    ai_cards: list[dict[str, Any]] = []
    for cid in scope.bundle.card_ids:
        card = scope.cards[cid]
        kind = card.get("kind")
        label = (names or {}).get(cid) or card_label(card)
        basis.append({"cardId": cid, "kind": kind, "label": label, "usedInBody": cid in used})
        if kind in AI_KINDS:
            ai_cards.append({"cardId": cid, "kind": kind, "runId": card.get(RUN_ID_KEYS[kind]),
                             "text": card.get("text")})
        elif kind in EVIDENCE_KINDS and cid not in used:
            appendix.append({"cardId": cid, "kind": kind, "label": label, "content": _content(scope, card, label)})
    return appendix, basis, ai_cards
