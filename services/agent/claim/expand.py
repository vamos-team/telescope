"""① expand: 고른 캔버스 카드만 근거 줄·메모·연결로 펼친다(docs/ai/agent-summary.md 6장 ①).

기준 시점 이후의 값과 허용 문서 밖의 문서는 줄을 만들지 않는다. 비어도 다른 자료로 채우지 않는다(K2).
고르지 않은 카드는 읽지 않는다(단, compare/chart 카드의 원본 표는 sources를 따라 펼친다).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from analysis.common import doc_cite, quarter_end, table_cite, to_bil
from analysis.sources import CardSkipped, DocCardSource, TableSource
from job_shell.jobs.pipeline import JobContext, PipelineError

MAX_LINES = 300
NO_DATA_VERSION_WARNING = "재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다."
EMPTY_EVIDENCE_MESSAGE = "정리할 근거가 없습니다. 표·문서 카드를 골라 주세요."
TOO_MANY_LINES_MESSAGE = "고른 근거가 너무 많습니다. 카드를 줄여 주세요."

KIND_TITLE = {
    "table": "표 카드",
    "compare": "비교 카드",
    "chart": "비교 카드",
    "dash": "대시보드 카드",
    "memo": "메모 카드",
    "doc": "문서 카드",
    "summary": "AI 정리 카드",
}


@dataclass(frozen=True)
class SummarySources:
    """정리 에이전트에 주입하는 자료 조회 함수(문서 검색은 쓰지 않는다)."""

    tables: TableSource
    doc_card: DocCardSource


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
            continue
        cite = table_cite(card["tableId"], cell.row, cell.col)
        out[cite] = {
            "cite": cite,
            "cardId": card["id"],
            "source": "공시",
            "company": cell.company,
            "tags": [cell.tag] if cell.tag else [],
            "label": cell.label,
            "period": cell.period,
            "value": value,
            "unit": unit,
            "edited": edited,
            "text": None,
            "publishedDate": cell.published_date.isoformat(),
            "basis": cell.basis,
            "row": cell.row,
            "col": cell.col,
            "months": cell.months,
            # 증감은 반올림 전 원래 값으로 계산한다(#434). 편집된 셀은 raw 없음
            "raw": None if edited else cell.value,
            "rawUnit": cell.unit,
        }
    return out


def _doc_lines(card: dict[str, Any], vid: str, info: Any, published: date) -> dict[str, dict[str, Any]]:
    base = {
        "cardId": card["id"],
        "source": info.source,
        "company": info.company,
        "tags": list(info.tags),
        "edited": False,
        "publishedDate": published.isoformat(),
    }
    summary = (info.summary or "").strip()
    cite = doc_cite(vid)
    out = {
        cite: {
            **base,
            "cite": cite,
            "label": info.title,
            "period": None,
            "value": None,
            "unit": None,
            "text": summary or info.title,
        }
    }
    for i, f in enumerate(info.figures):
        value, unit = to_bil(f.value, f.unit)
        fc = doc_cite(vid, i if f.index is None else f.index)
        out[fc] = {**base, "cite": fc, "label": f.label, "period": f.period, "value": value, "unit": unit, "text": None}
    return out


def expand(
    ctx: JobContext,
    payload: dict[str, Any],
    sources: SummarySources,
    *,
    max_lines: int = MAX_LINES,
) -> dict[str, Any]:
    """고른 카드만 펼쳐 lines, memos, links, expanded_source_card_ids, skipped, warnings를 반환한다."""
    if ctx.as_of_date is None:
        raise PipelineError("기준 시점이 없어 정리 글을 만들 수 없습니다.")
    as_of = ctx.as_of_date
    canvas = payload.get("canvas") or {}
    all_cards = [c for c in canvas.get("cards") or [] if isinstance(c, dict) and c.get("id")]
    by_id = {c["id"]: c for c in all_cards}
    selected_ids: list[str] = list(dict.fromkeys(payload.get("selected_card_ids") or []))
    all_links: list[dict[str, Any]] = canvas.get("links") or []

    allowed_ids = ctx.allowed_document_version_ids or frozenset()
    allowed = {
        d["document_id"]: d
        for d in payload.get("allowed_documents") or []
        if d.get("document_version_id") in allowed_ids
    }
    data_version = payload.get("data_version")

    lines: dict[str, dict[str, Any]] = {}
    memos: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    warnings: list[str] = []
    used_card_ids: list[str] = []
    expanded_source_ids: list[str] = []
    titles: dict[str, str] = {}
    fetched_table_ids: set[str] = set()

    def expand_table(table_card: dict[str, Any], owner_card_id: str, *, is_expanded_source: bool = False) -> bool:
        tid = table_card["id"]
        table_id = table_card.get("tableId")
        if not isinstance(table_id, str) or not table_id.strip():
            skipped.append({"cardId": owner_card_id, "reason": "NO_TABLE_ID"})
            return False
        titles[tid] = f"표 카드 {table_id}"
        if data_version is None:
            skipped.append({"cardId": owner_card_id, "reason": "NO_DATA_VERSION"})
            if NO_DATA_VERSION_WARNING not in warnings:
                warnings.append(NO_DATA_VERSION_WARNING)
            return False
        if tid not in fetched_table_ids:
            try:
                cells = sources.tables(ctx, data_version, table_card)
            except CardSkipped as e:
                skipped.append({"cardId": owner_card_id, "reason": e.reason})
                return False
            lines.update(_table_lines(table_card, cells, as_of))
            fetched_table_ids.add(tid)
        if is_expanded_source and tid not in expanded_source_ids:
            expanded_source_ids.append(tid)
        return True

    for cid in selected_ids:
        card = by_id.get(cid)
        if card is None:
            skipped.append({"cardId": cid, "reason": "CARD_NOT_FOUND"})
            continue
        kind = card.get("kind")
        titles[cid] = KIND_TITLE.get(kind, "카드")

        if kind == "table":
            if expand_table(card, cid):
                used_card_ids.append(cid)
        elif kind in ("compare", "chart"):
            src_ids = [s for s in card.get("sources") or [] if isinstance(s, str)]
            any_ok = False
            missing = False
            for sid in src_ids:
                src_card = by_id.get(sid)
                if src_card is None or src_card.get("kind") != "table":
                    missing = True
                    continue
                if expand_table(src_card, cid, is_expanded_source=True):
                    any_ok = True
            if not src_ids or (missing and not any_ok):
                skipped.append({"cardId": cid, "reason": "SOURCE_MISSING"})
                continue
            if any_ok:
                used_card_ids.append(cid)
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
            if published > as_of:
                skipped.append({"cardId": cid, "reason": "DOC_AFTER_AS_OF"})
                continue
            vid = doc["document_version_id"]
            titles[cid] = info.title
            lines.update(_doc_lines(card, vid, info, published))
            if getattr(info, "skipped_figures", 0):
                warnings.append(f"{info.title}의 수치 {info.skipped_figures}개는 값이 없거나 형식이 맞지 않아 뺐습니다.")
            used_card_ids.append(cid)
        elif kind == "memo":
            text = (card.get("text") or "").strip()
            if text:
                memos.append({"where": "메모 카드", "cardId": cid, "text": text})
                used_card_ids.append(cid)
        elif kind == "dash":
            skipped.append({"cardId": cid, "reason": "DASH_NOT_SUPPORTED"})
            continue
        elif kind == "summary":
            skipped.append({"cardId": cid, "reason": "SUMMARY_NOT_SUPPORTED"})
            continue
        else:
            skipped.append({"cardId": cid, "reason": "UNSUPPORTED_KIND"})
            continue

        # 고른 카드에 달린 카드 메모는 근거 줄이 아니라 맥락(memos)으로 넘긴다
        card_memo = (card.get("memo") or "").strip()
        if card_memo:
            memos.append({"where": f"카드 메모 · {titles[cid]}", "cardId": cid, "text": card_memo})
            if cid not in used_card_ids:
                used_card_ids.append(cid)

    active_ids = set(selected_ids) | set(expanded_source_ids)
    links: list[dict[str, Any]] = []
    for link in all_links:
        src, tgt = link.get("source"), link.get("target")
        if src in active_ids and tgt in active_ids:
            memo_text = (link.get("memo") or "").strip() or None
            links.append({"id": link.get("id"), "source": src, "target": tgt, "memo": memo_text})
            if memo_text:
                src_title = titles.get(src, "카드")
                tgt_title = titles.get(tgt, "카드")
                memos.append({"where": f"선 메모 · {src_title} — {tgt_title}", "cardId": None, "text": memo_text})

    if len(lines) > max_lines:
        raise PipelineError(TOO_MANY_LINES_MESSAGE)
    if not lines and not memos:
        raise PipelineError(EMPTY_EVIDENCE_MESSAGE)

    return {
        "lines": lines,
        "memos": memos,
        "links": links,
        "used_card_ids": used_card_ids,
        "expanded_source_card_ids": expanded_source_ids,
        "skipped": skipped,
        "warnings": warnings,
    }
