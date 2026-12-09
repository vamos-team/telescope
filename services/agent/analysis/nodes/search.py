"""④ search: 주장마다 근거 후보를 모은다(설계 문서 6장 ④, 5.5).

첫 회차 검색어는 주장 문장, 다시 찾을 때는 판정이 준 nextQuery다. 다시 찾을 때마다 retries를 1 올린다.
주장마다 허용된 공용 문서 전체에서 한 번 찾고, 주장과 이어진 공용 문서 카드가 있으면 그 문서들로 좁혀 한 번 더 찾는다.
허용 공용 문서나 판의 임베딩 모델이 없으면 검색하지 않는다(전체 문서로 되돌리지 않는다).
"""

import inspect
import time
from typing import Any

from analysis.common import company_ok, doc_cite
from analysis.sources import SearchDeadlineExceeded, SearchSource, Sources
from analysis.state import DEADLINE_WARNING, AnalysisState

MAX_CANDIDATES = 40
MAX_TEXT = 800


def _accepts_timeout(fn: SearchSource) -> bool:
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == "timeout" or p.kind == inspect.Parameter.VAR_KEYWORD for p in params)


def _search_call(
    fn: SearchSource,
    ctx: Any,
    query: str,
    company: str | None,
    versions: list[str] | None,
    deadline_at: float | None,
    *,
    bounded: bool,
    with_timeout: bool,
) -> list[Any]:
    if not bounded or deadline_at is None:
        return fn(ctx, query, company, versions)
    remaining = deadline_at - time.monotonic()
    if remaining <= 0:
        raise SearchDeadlineExceeded()
    if with_timeout:
        return fn(ctx, query, company, versions, timeout=remaining)
    return fn(ctx, query, company, versions)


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


def _join_snippets(snippets: list[str], prev: str | None) -> str:
    """이번 회차 조각(좁힌 검색 우선)을 앞에 두고 이전 회차 문장을 뒤에 이어 MAX_TEXT 안에 담는다."""
    parts: list[str] = []
    for text in snippets:
        if text not in parts:
            parts.append(text)
    if prev and prev not in " … ".join(parts):
        parts.append(prev)
    return " … ".join(parts)[:MAX_TEXT]


def _requests(claim: dict[str, Any], links: list[dict[str, Any]],
              scope_of: dict[str, str]) -> list[tuple[str, str | None, list[str] | None]]:
    """주장 하나의 검색 요청 (검색어, 회사, versions). 이어진 공용 문서로 좁힌 검색이 먼저다."""
    query = claim["text"] if not claim["queries"] else claim["nextQuery"]
    narrow = sorted({scope_of[c] for c in near_cards(claim, links) if c in scope_of})
    return [*([(query, None, narrow)] if narrow else []), (query, claim["company"], None)]


def search(state: AnalysisState, sources: Sources, deadline_seconds: float | None = None) -> dict[str, Any]:
    ctx, payload = state["ctx"], state["payload"]
    as_of = ctx.as_of_date
    keys = ctx.allowed_document_keys
    dv = ctx.data_version
    can_search = bool(keys) and dv is not None and bool(dv.embed)
    links = (payload.get("canvas") or {}).get("links") or []
    lines: dict[str, dict[str, Any]] = dict(state.get("lines") or {})
    scope_of = {d["cardId"]: d["versionId"] for d in state.get("scope_cards") or []}
    # 조각 줄이 소속 카드 목록(cardIds)을 갖게 한다(이어진 범위 카드면 linked 플래그가 붙는다)
    cards_of_version: dict[str, list[str]] = {}
    for d in [*(state.get("scope_cards") or []), *(state.get("doc_cards") or [])]:
        cards = cards_of_version.setdefault(d["versionId"], [])
        if d["cardId"] not in cards:
            cards.append(d["cardId"])
    deadline_at = None if deadline_seconds is None or "started" not in state else state["started"] + deadline_seconds
    with_timeout = _accepts_timeout(sources.search)
    new_lines: dict[str, dict[str, Any]] = {}
    updates: dict[str, dict[str, Any]] = {}
    timed_out = False
    pending = state.get("pending") or []
    requests = {cid: _requests(state["claims"][cid], links, scope_of) if can_search else [] for cid in pending}

    batched: dict[str, list[Any] | None] | None = None
    if sources.search_many is not None and can_search and pending:
        bounded = deadline_at is not None and all(state["claims"][cid]["queries"] for cid in pending)
        flat = [(cid, r) for cid in pending for r in requests[cid]]
        try:
            if bounded:
                remaining = deadline_at - time.monotonic()
                if remaining <= 0:
                    raise SearchDeadlineExceeded()
                results = sources.search_many(ctx, [r for _, r in flat], timeout=remaining)
            else:
                results = sources.search_many(ctx, [r for _, r in flat])
        except SearchDeadlineExceeded as e:
            results = e.partial or [None] * len(flat)
        batched = {cid: [] for cid in pending}
        for (cid, _), found_chunks in zip(flat, results, strict=True):
            if found_chunks is None:
                batched[cid] = None
            elif batched[cid] is not None:
                batched[cid] += found_chunks

    for cid in pending:
        claim = state["claims"][cid]
        first = not claim["queries"]
        bounded = not first and deadline_at is not None
        if batched is None and bounded and timed_out:
            updates[cid] = {"nextQuery": None}
            continue
        query = claim["text"] if first else claim["nextQuery"]
        near = near_cards(claim, links)
        own_cite = doc_cite(claim["originVersionId"]) if claim.get("originVersionId") else None
        found: list[str] = []
        claim_texts: dict[str, str] = dict(claim.get("chunkTexts") or {})
        round_snippets: dict[str, list[str]] = {}

        # 이어진 공용 문서로 좁힌 검색을 먼저 넣어 800자 한도 안에서 일반 검색에 밀리지 않게 한다
        try:
            if batched is None:
                chunks = [chunk for request in requests[cid]
                          for chunk in _search_call(sources.search, ctx, *request, deadline_at,
                                                    bounded=bounded, with_timeout=with_timeout)]
            elif (chunks := batched[cid]) is None:
                raise SearchDeadlineExceeded()
        except SearchDeadlineExceeded:
            timed_out = True
            updates[cid] = {"nextQuery": None}
            continue
        for chunk in chunks:
            if chunk.published_date > as_of or chunk.document_version_id not in keys:
                continue  # retrieval이 거르지만 한 번 더 본다(C9)
            cite = doc_cite(chunk.document_version_id)
            if cite == own_cite:
                continue
            line = new_lines.get(cite) or lines.get(cite)
            if line is None:
                line = {"cite": cite, "cardIds": list(cards_of_version.get(chunk.document_version_id, ())),
                        "source": chunk.source, "company": chunk.company, "tags": list(chunk.tags), "label": chunk.title,
                        "period": None, "value": None, "unit": None, "edited": False, "text": chunk.text[:MAX_TEXT],
                        "publishedDate": chunk.published_date.isoformat(), "fromSearch": True}
                new_lines[cite] = line
            elif chunk.text not in (line["text"] or ""):
                # 같은 문서의 다른 조각은 cite가 같다. 공용 메타 줄에도 문장을 이어 둔다
                new_lines[cite] = {**line, "text": f"{line['text']} … {chunk.text}"[:MAX_TEXT]}
            round_snippets.setdefault(cite, []).append(chunk.text)
            found.append(cite)

        for cite, snippets in round_snippets.items():
            claim_texts[cite] = _join_snippets(snippets, claim_texts.get(cite))

        canvas_hits = sorted(
            [
                c for c, line in lines.items()
                if not line.get("fromSearch")
                and (card_ids := _card_ids(line)) and claim.get("originCard") not in card_ids and c != own_cite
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
            "chunkTexts": claim_texts,
        }
    if timed_out:
        return {"lines": new_lines, "claims": updates, "pending": [], "warnings": [DEADLINE_WARNING]}
    return {"lines": new_lines, "claims": updates}


def ranked(candidates: list[str], flags: dict[str, dict[str, bool]]) -> list[str]:
    """판정에 보낼 후보. 많으면 이어진 카드, 같은 태그, 같은 회사 순으로 자른다."""
    def key(c: str) -> tuple[bool, bool, bool]:
        f = flags.get(c, {})
        return (not f.get("linked"), not f.get("sameTag"), not f.get("sameCompany"))
    return sorted(candidates, key=key)[:MAX_CANDIDATES]
