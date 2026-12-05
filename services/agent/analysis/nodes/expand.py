"""① expand: 캔버스 카드를 근거 줄·메모 문장으로 펼친다(설계 문서 6장 ①).

기준 시점 이후의 값과 허용 문서 밖의 문서는 줄을 만들지 않는다. 비어도 다른 자료로 채우지 않는다(K4).
"""

from datetime import date
from typing import Any

from analysis.common import doc_cite, quarter_end, sentences, table_cite, to_bil, year_ago
from analysis.sources import CardSkipped, Sources
from analysis.state import AnalysisState

KIND_TITLE = {"table": "표 카드", "compare": "비교 카드", "chart": "시각화 카드", "dash": "대시보드 카드", "memo": "메모 카드", "doc": "문서 카드"}
NO_DATA_VERSION_WARNING = "재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다."


def _within(as_of: date, published: date, period: str | None) -> bool:
    return published <= as_of and (period is None or quarter_end(period) <= as_of)


def _edited_value(card: dict[str, Any], row: int, col: int) -> tuple[bool, float | None]:
    edits = card.get("edits") or {}
    key = f"{row},{col}"
    return (True, edits[key]) if key in edits else (False, None)


def _table_lines(card: dict[str, Any], cells: list, as_of: date) -> dict[str, dict[str, Any]]:
    rows, cols = set(card.get("rows") or []), set(card.get("cols") or [])
    out: dict[str, dict[str, Any]] = {}
    for cell in cells:
        if cell.row not in rows or cell.col not in cols or not _within(as_of, cell.published_date, cell.period):
            continue
        edited, edit_value = _edited_value(card, cell.row, cell.col)
        value, unit = to_bil(edit_value if edited else cell.value, cell.unit)
        if value is None and not edited:
            continue  # 값 없는 머리 행
        cite = table_cite(card["tableId"], cell.row, cell.col)
        out[cite] = {
            "cite": cite, "cardId": card["id"], "source": "공시", "company": cell.company,
            "tags": [cell.tag] if cell.tag else [], "label": cell.label, "period": cell.period,
            "value": value, "unit": unit, "edited": edited, "text": None,
            "publishedDate": cell.published_date.isoformat(), "basis": cell.basis, "row": cell.row, "col": cell.col,
            "months": cell.months,
            # 증감은 반올림 전 원래 값으로 계산한다. 십억원 소수 첫째 자리로 반올림하면 작은 계정의 증감이 사라진다
            "raw": None if edited else cell.value, "rawUnit": cell.unit,
        }
    _add_changes(out)
    return out


def _add_changes(lines: dict[str, dict[str, Any]]) -> None:
    """공시 셀마다 1년 전 같은 기간 값과 견준 증감(change)을 코드로 계산해 붙인다. LLM은 증감을 계산하지 않는다.

    같은 표 · 같은 행 · 같은 기간 길이(3개월 · 누적 · 시점)끼리만 견준다. 길이가 다른 값을 빼면 틀린 증감이 나온다.
    한쪽이라도 담당자가 고친 값이면 공시 대조가 아니므로 붙이지 않는다. 견줄 값이 없으면 None이다.
    """
    by_key = {(line["row"], line["months"], line["rawUnit"], line["period"]): line
              for line in lines.values() if line["raw"] is not None}
    for line in lines.values():
        line["change"] = None
        if line["raw"] is None or not line["period"]:
            continue
        prev = by_key.get((line["row"], line["months"], line["rawUnit"], year_ago(line["period"])))
        if prev is None:
            continue
        raw_diff = line["raw"] - prev["raw"]
        line["change"] = {
            "vs": prev["period"], "prev": prev["value"], "diff": to_bil(raw_diff, line["rawUnit"])[0],
            "pct": round(raw_diff / abs(prev["raw"]) * 100, 1) if prev["raw"] else None,
            "direction": "증가" if raw_diff > 0 else "감소" if raw_diff < 0 else "같음",
        }


def _doc_lines(card: dict[str, Any], vid: str, info, published: date) -> dict[str, dict[str, Any]]:
    base = {"cardId": card["id"], "source": info.source, "company": info.company, "tags": list(info.tags),
            "edited": False, "publishedDate": published.isoformat()}
    summary = (info.summary or "").strip()
    cite = doc_cite(vid)
    out = {cite: {**base, "cite": cite, "label": info.title, "period": None, "value": None, "unit": None,
                  "text": summary or info.title}}
    # 문서는 발행일로만 거른다(허용 문서 목록). 기준 시점 전에 발행된 계획·전망 수치는 기간이 뒤여도 쓴다
    for i, f in enumerate(info.figures):
        value, unit = to_bil(f.value, f.unit)
        fc = doc_cite(vid, i if f.index is None else f.index)
        out[fc] = {**base, "cite": fc, "label": f.label, "period": f.period, "value": value, "unit": unit, "text": None}
    return out


def expand(state: AnalysisState, sources: Sources) -> dict[str, Any]:
    ctx, payload = state["ctx"], state["payload"]
    as_of = ctx.as_of_date
    canvas = payload.get("canvas") or {}
    cards: list[dict[str, Any]] = [c for c in canvas.get("cards") or [] if isinstance(c, dict) and c.get("id")]
    links: list[dict[str, Any]] = canvas.get("links") or []
    allowed_ids = ctx.allowed_document_version_ids or frozenset()
    allowed = {d["document_id"]: d for d in payload.get("allowed_documents") or []
               if d.get("document_version_id") in allowed_ids}
    data_version = payload.get("data_version")

    lines: dict[str, dict[str, Any]] = {}
    titles: dict[str, dict[str, Any]] = {}
    skipped: list[dict[str, str]] = []
    doc_cards: list[dict[str, Any]] = []
    warnings: list[str] = list(sources.notices)

    for card in cards:
        kind, cid = card.get("kind"), card["id"]
        titles[cid] = {"kind": kind, "title": KIND_TITLE.get(kind, "카드")}
        if kind == "table":
            if not isinstance(card.get("tableId"), str) or not card["tableId"].strip():
                skipped.append({"cardId": cid, "reason": "NO_TABLE_ID"})
                continue
            titles[cid]["title"] = f"표 카드 {card['tableId']}"
            if data_version is None:
                skipped.append({"cardId": cid, "reason": "NO_DATA_VERSION"})
                if NO_DATA_VERSION_WARNING not in warnings:
                    warnings.append(NO_DATA_VERSION_WARNING)
                continue
            try:
                cells = sources.tables(ctx, data_version, card)
            except CardSkipped as e:
                skipped.append({"cardId": cid, "reason": e.reason})
                continue
            lines.update(_table_lines(card, cells, as_of))
        elif kind == "doc":
            doc = allowed.get(card.get("docId"))
            if doc is None:
                skipped.append({"cardId": cid, "reason": "DOC_NOT_ALLOWED"})
                continue
            try:
                info = sources.doc_card(ctx, doc, card)
            except CardSkipped as e:
                skipped.append({"cardId": cid, "reason": e.reason})
                continue
            if info is None:
                skipped.append({"cardId": cid, "reason": "DOC_NOT_FOUND"})
                continue
            published = date.fromisoformat(str(doc["published_date"]))
            vid = doc["document_version_id"]
            titles[cid]["title"] = info.title
            lines.update(_doc_lines(card, vid, info, published))
            if info.skipped_figures:
                warnings.append(f"{info.title}의 수치 {info.skipped_figures}개는 값이 없거나 형식이 맞지 않아 뺐습니다.")
            summary = (info.summary or "").strip()
            title_only = not summary or summary == info.title.strip()
            first = sentences(info.title if title_only else summary)
            doc_cards.append({"cardId": cid, "source": info.source, "company": info.company, "title": info.title,
                              "sentence": first[0] if first else info.title, "titleOnly": title_only,
                              "tags": list(info.tags), "versionId": vid})
        elif kind == "dash":
            skipped.append({"cardId": cid, "reason": "DASH_NOT_SUPPORTED"})

    memo_sentences = _memo_sentences(cards, links, titles)
    return {"lines": lines, "cards": titles, "memo_sentences": memo_sentences, "doc_cards": doc_cards,
            "skipped": skipped, "warnings": warnings}


def _memo_sentences(cards: list[dict[str, Any]], links: list[dict[str, Any]],
                    titles: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """메모 카드, 카드 메모, 선 메모를 문장으로 나눈다. key는 'm{메모 순번}.{문장 순번}'이다."""
    notes: list[dict[str, Any]] = []
    for card in cards:
        if card.get("kind") == "memo" and (card.get("text") or "").strip():
            notes.append({"text": card["text"], "where": "메모 카드", "cardId": card["id"], "linkId": None,
                          "author": card.get("createdBy")})
        if (card.get("memo") or "").strip():
            notes.append({"text": card["memo"], "where": f"카드 메모 · {titles[card['id']]['title']}",
                          "cardId": card["id"], "linkId": None, "author": card.get("memoBy")})
    for link in links:
        if (link.get("memo") or "").strip():
            src = titles.get(link.get("source"), {}).get("title", "카드")
            tgt = titles.get(link.get("target"), {}).get("title", "카드")
            notes.append({"text": link["memo"], "where": f"선 메모 · {src} — {tgt}", "cardId": None,
                          "linkId": link.get("id"), "author": link.get("memoBy")})
    out = []
    for n, note in enumerate(notes, start=1):
        for i, text in enumerate(sentences(note["text"])):
            out.append({"key": f"m{n}.{i}", "text": text, "where": note["where"], "cardId": note["cardId"],
                        "linkId": note["linkId"], "author": note["author"]})
    return out
