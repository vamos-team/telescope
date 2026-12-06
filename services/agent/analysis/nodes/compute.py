"""② compute: 숫자 계산과 코드 지적(설계 문서 6장 ②). LLM을 거치지 않는다."""

from typing import Any

from analysis.common import fmt, quarter_label, resolve_line, table_cite
from analysis.state import AnalysisState

MAX_MOVES = 5
MOVES_TITLE = "캔버스 표에서 크게 움직인 계정"


def _pct(prv: float, cur: float) -> str:
    p = (cur - prv) / abs(prv) * 100
    return f"{'+' if p >= 0 else ''}{p:.1f}%"


def compute(state: AnalysisState) -> dict[str, Any]:
    payload, lines = state["payload"], state.get("lines") or {}
    canvas = payload.get("canvas") or {}
    cards = [c for c in canvas.get("cards") or [] if isinstance(c, dict) and c.get("id")]
    links = canvas.get("links") or []

    moves: list[tuple[float, dict[str, Any]]] = []
    for card in cards:
        cols = card.get("cols") or []
        if card.get("kind") != "table" or len(cols) < 2 or not card.get("tableId"):
            continue
        vcol = card.get("vcol") if card.get("vcol") in cols else cols[0]
        for row in card.get("rows") or []:
            cur = lines.get(table_cite(card["tableId"], row, vcol))
            if not cur:
                continue
            cur = resolve_line(cur, card_id=card["id"])
            if cur["value"] is None:
                continue
            prv = _base(card["tableId"], row, [c for c in cols if c != vcol], cur, lines, card["id"])
            if prv is None:
                continue
            # 두 공시를 섞으면 발행일이 가장 늦은 근거를 cite로 붙인다(K6)
            latest = max((cur, prv), key=lambda line: line["publishedDate"])
            text = (f"{cur['company']} {cur['label']}: {quarter_label(prv['period'])} {fmt(prv['value'])} → "
                    f"{quarter_label(cur['period'])} {fmt(cur['value'])}{cur['unit']} ({_pct(prv['value'], cur['value'])})")
            moves.append((abs((cur["value"] - prv["value"]) / prv["value"]),
                          {"text": text, "cite": latest["cite"], "publishedDate": latest["publishedDate"]}))
    moves.sort(key=lambda m: m[0], reverse=True)
    facts = [m for _, m in moves[:MAX_MOVES]]

    skipped = {s["cardId"] for s in state.get("skipped") or []}
    return {"facts": facts, "code_findings": _findings(cards, links, lines, skipped)}


def _base(table_id: str, row: int, others: list[int], cur: dict[str, Any],
          lines: dict[str, dict[str, Any]], card_id: str) -> dict[str, Any] | None:
    """증감의 기준 값. 카드 열 순서대로 보아, 기간 길이(3개월·누적·시점)와 단위가 같고 기간이 다른 첫 값을 고른다.
    3개월 값과 누적 값을 서로 빼면 틀린 증감률이 나온다."""
    for col in others:
        prv = lines.get(table_cite(table_id, row, col))
        if not prv:
            continue
        prv = resolve_line(prv, card_id=card_id)
        if (prv["value"] and prv["unit"] == cur["unit"] and prv.get("months") == cur.get("months")
                and prv["period"] != cur["period"]):
            return prv
    return None


def _findings(cards: list[dict[str, Any]], links: list[dict[str, Any]], lines: dict[str, dict[str, Any]],
              skipped: set[str]) -> list[dict[str, Any]]:
    """건너뛴 카드(meta.skippedCards)는 검토하지 않았으므로 지적하지 않는다."""
    by_id = {c["id"]: c for c in cards}
    linked = {e for link in links for e in (link.get("source"), link.get("target"))}
    in_compare = {s for c in cards if c.get("kind") in ("compare", "chart") for s in c.get("sources") or []}
    basis_of: dict[str, set[str]] = {}
    for line in lines.values():
        if line["source"] == "공시" and line.get("basis"):
            for cid in line.get("cardIds") or ():
                basis_of.setdefault(cid, set()).add(line["basis"])

    out: list[dict[str, Any]] = []
    for card in cards:
        cid, kind = card["id"], card.get("kind")
        if cid in skipped:
            continue
        if kind in ("compare", "chart"):
            bases = set().union(*(basis_of.get(s, set()) for s in card.get("sources") or [] if s in by_id))
            if len(bases) > 1:
                out.append({"cardId": cid, "level": "warn", "text": "연결과 별도 값이 한 비교에 섞여 있습니다", "ref": "check"})
        if kind == "table" and card.get("edits"):
            out.append({"cardId": cid, "level": "warn", "text": f"사용자 수정값 {len(card['edits'])}개", "ref": "check"})
        if cid not in linked and cid not in in_compare and kind not in ("compare", "chart"):
            out.append({"cardId": cid, "level": "warn", "text": "다른 카드와 연결 없음", "ref": "check"})
    return out
