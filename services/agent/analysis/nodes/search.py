"""④ search: 주장마다 근거 후보를 모은다(설계 문서 6장 ④, 5.5).

첫 회차 검색어는 주장 문장, 다시 찾을 때는 판정이 준 nextQuery다. 다시 찾을 때마다 retries를 1 올린다.
허용 문서가 없으면 검색하지 않는다(전체 문서로 되돌리지 않는다).
"""

from typing import Any

from analysis.common import company_ok, doc_cite
from analysis.sources import Sources
from analysis.state import AnalysisState

MAX_CANDIDATES = 40
MAX_TEXT = 800


def near_cards(claim: dict[str, Any], links: list[dict[str, Any]]) -> set[str]:
    """주장 카드와 선으로 이어진 카드. 선 메모 주장은 그 선의 양 끝 카드다."""
    near: set[str] = set()
    cid = claim.get("cardId")
    for link in links:
        s, t = link.get("source"), link.get("target")
        if cid and cid in (s, t):
            near.add(t if s == cid else s)
        if claim.get("linkId") and link.get("id") == claim["linkId"]:
            near.update(x for x in (s, t) if x)
    # 카드 메모 주장은 그 카드 자신도 가까운 카드다. 문서 카드 주장은 자기 카드를 근거에서 뺀다
    if cid and not claim.get("originCard"):
        near.add(cid)
    return near


def _card_ids(line: dict[str, Any]) -> list[str]:
    return line.get("cardIds") or []


def _canvas_hit_key(cite: str, line: dict[str, Any]) -> tuple:
    """캔버스 근거의 카드 순서 독립 정렬 키. 표 셀은 (표 ID, 행, 열), 나머지는 cite 순."""
    if "row" in line and "col" in line:
        return (0, cite.split("#", 1)[0], line["row"], line["col"], cite)
    return (1, cite, 0, 0, cite)


def search(state: AnalysisState, sources: Sources) -> dict[str, Any]:
    ctx, payload = state["ctx"], state["payload"]
    as_of = ctx.as_of_date
    allowed = sorted(ctx.allowed_document_version_ids or [])
    links = (payload.get("canvas") or {}).get("links") or []
    lines: dict[str, dict[str, Any]] = dict(state.get("lines") or {})
    cards_of_version: dict[str, list[str]] = {}
    for d in state.get("doc_cards") or []:
        cards = cards_of_version.setdefault(d["versionId"], [])
        if d["cardId"] not in cards:
            cards.append(d["cardId"])
    new_lines: dict[str, dict[str, Any]] = {}
    updates: dict[str, dict[str, Any]] = {}

    for cid in state.get("pending") or []:
        claim = state["claims"][cid]
        first = not claim["queries"]
        query = claim["text"] if first else claim["nextQuery"]
        near = near_cards(claim, links)
        own_cite = doc_cite(claim["originVersionId"]) if claim.get("originVersionId") else None
        found: list[str] = []

        for chunk in sources.search(ctx, query, allowed, claim["company"]) if allowed else []:
            if chunk.published_date > as_of or chunk.document_version_id not in allowed:
                continue  # retrieval이 거르지만 한 번 더 본다(C9)
            cite = doc_cite(chunk.document_version_id)
            if cite == own_cite:
                continue
            line = lines.get(cite) or new_lines.get(cite)
            if line is None:
                line = {"cite": cite, "cardIds": list(cards_of_version.get(chunk.document_version_id, ())),
                        "source": chunk.source, "company": chunk.company, "tags": list(chunk.tags), "label": chunk.title,
                        "period": None, "value": None, "unit": None, "edited": False, "text": chunk.text,
                        "publishedDate": chunk.published_date.isoformat()}
            elif chunk.text not in (line["text"] or ""):
                # 같은 문서의 다른 조각은 cite가 같다. 문장을 이어 붙인다
                line = {**line, "text": f"{line['text']} … {chunk.text}"[:MAX_TEXT]}
            new_lines[cite] = line
            found.append(cite)

        canvas_hits = sorted(
            [
                c for c, line in lines.items()
                if (card_ids := _card_ids(line)) and claim.get("originCard") not in card_ids and c != own_cite
                and (set(claim["tags"]) & set(line["tags"]) if claim["tags"] else bool(near.intersection(card_ids)))
                and company_ok(claim["company"], line["company"])
            ],
            key=lambda c: _canvas_hit_key(c, lines[c]),
        )
        candidates = list(dict.fromkeys([*claim["candidates"], *found, *canvas_hits]))
        merged = {**lines, **new_lines}
        flags = {c: {"sameTag": bool(set(claim["tags"]) & set(merged[c]["tags"])),
                     "linked": bool(near.intersection(_card_ids(merged[c]))),
                     "sameCompany": claim["company"] is None or company_ok(claim["company"], merged[c]["company"])}
                 for c in candidates}
        updates[cid] = {
            "queries": [*claim["queries"], query],
            "retries": claim["retries"] + (0 if first else 1),
            "candidates": candidates,
            "flags": flags,
        }
    return {"lines": new_lines, "claims": updates}


def ranked(candidates: list[str], flags: dict[str, dict[str, bool]]) -> list[str]:
    """판정에 보낼 후보. 많으면 이어진 카드, 같은 태그, 같은 회사 순으로 자른다."""
    def key(c: str) -> tuple[bool, bool, bool]:
        f = flags.get(c, {})
        return (not f.get("linked"), not f.get("sameTag"), not f.get("sameCompany"))
    return sorted(candidates, key=key)[:MAX_CANDIDATES]
