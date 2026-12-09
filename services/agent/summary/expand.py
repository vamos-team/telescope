"""① expand: 고른 캔버스 카드만 근거 줄·메모·연결로 펼친다(docs/ai/agent-summary.md 6장 ①).

기준 시점 이후의 값과 허용 문서 밖의 문서는 줄을 만들지 않는다. 비어도 다른 자료로 채우지 않는다(K2).
고르지 않은 카드는 읽지 않는다(단, compare/chart 카드의 원본 표는 sources를 따라 펼친다).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from analysis.common import TO_BIL, doc_cite, quarter_end, table_cite
from analysis.nodes.expand import _chart_args, _dash_lines
from analysis.sources import CardSkipped, ChartSource, DocCardSource, TableSource
from job_shell.jobs.pipeline import JobContext, PipelineError

MAX_LINES = 300
UNIT = "억원"
BIL_UNIT = "십억원"
NO_DATA_VERSION_WARNING = "재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다."
EMPTY_EVIDENCE_MESSAGE = "정리할 근거 자료가 없습니다. 표·문서 카드를 골라 주세요."
NEWS_WARNING = "뉴스 카드는 아직 근거로 쓰지 못해 정리에서 뺐습니다."
TOO_MANY_LINES_MESSAGE = "고른 근거가 너무 많습니다. 카드를 줄여 주세요."
EDIT_CONFLICT_WARNING = "같은 공시 셀을 카드마다 다른 값으로 고친 셀은 어느 값인지 정할 수 없어 근거에서 뺐습니다."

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
    # 대시보드 카드 자료 함수(retrieval `build_chart`). 없으면 대시보드 카드를 DASH_NOT_SUPPORTED로 건너뛴다
    charts: ChartSource | None = None


def to_eok(value: float | None, unit: str) -> tuple[float | None, str]:
    """억원으로 바꾼 값(소수 첫째 자리)과 단위. 캔버스 카드 화면과 같은 단위·반올림이다(예: 5,523.1억원).
    모르는 단위(%, 명 등)는 그대로 둔다. 검토(analysis)의 십억원 변환(`to_bil`)과 배수 표를 함께 쓴다."""
    k = TO_BIL.get(unit)
    if k is None:
        return (None if value is None else round(value, 1)), unit
    return (None if value is None else round(value * k * 10, 1)), UNIT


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
        value, unit = to_eok(edit_value if edited else cell.value, cell.unit)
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
            # 증감과 수정값 충돌 판정은 반올림 전 표 단위 값으로 한다(#434). 수정값(edits)도 표 단위로 적혀 있다
            "raw": edit_value if edited else cell.value,
            "rawUnit": cell.unit,
        }
    return out


def _exact(line: dict[str, Any]) -> tuple[Any, ...]:
    """반올림 전 값으로 본 셀 값. 표시 값(십억원 소수 첫째 자리)이 같아도 원래 값이 다르면 다른 값이다.
    수정 여부는 넣지 않는다. 원래 값과 같은 값으로 고친 카드(edit_cell은 같은 값도 저장한다)는 충돌이 아니다."""
    raw = line.get("raw")
    return (raw if raw is not None else line["value"], line.get("rawUnit"))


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
        value, unit = to_eok(f.value, f.unit)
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
        raise PipelineError("기준 시점이 없어 정리를 만들 수 없습니다.")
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
    # 데이터 판은 서버가 고정한 ctx에서만 읽는다(K1). 자료 함수에는 그 값을 넘긴다
    data_version = (
        {"id": ctx.data_version.id, "duckdbPath": ctx.data_version.duckdb_path} if ctx.data_version else None
    )

    lines: dict[str, dict[str, Any]] = {}
    memos: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    warnings: list[str] = []
    used_card_ids: list[str] = []
    expanded_source_ids: list[str] = []
    titles: dict[str, str] = {}
    fetched: dict[str, dict[str, dict[str, Any]]] = {}  # 표 카드 ID → 그 카드의 근거 줄(아직 합치지 않음)
    merged_table_ids: set[str] = set()
    dash_charts: list[dict[str, str]] = []  # 고른 대시보드 카드의 build_chart 인자(차트 허용 목록에 쓴다)
    conflicted: set[str] = set()

    def merge_table_lines(added: dict[str, dict[str, Any]]) -> None:
        """같은 셀을 여러 표 카드가 담으면 값이 같을 때만 하나로 둔다. 카드마다 다르게 고쳤으면 그 셀을 뺀다.
        cite가 카드를 가리지 않아(K3) 어느 카드의 값인지 결과에 남길 수 없고, 고른 순서로 정하면 결과가 순서에 따라 바뀐다."""
        for cite, line in added.items():
            if cite in conflicted:
                continue
            old = lines.get(cite)
            if old is None:
                lines[cite] = line
            elif _exact(old) == _exact(line):
                if line["edited"] and not old["edited"]:
                    lines[cite] = {**old, "edited": True}
            else:
                del lines[cite]
                conflicted.add(cite)
                if EDIT_CONFLICT_WARNING not in warnings:
                    warnings.append(EDIT_CONFLICT_WARNING)

    def fetch_table(table_card: dict[str, Any], owner_card_id: str) -> bool:
        """표를 조회해 근거 줄을 만들어 두기만 한다. 합치기는 use_table이 한다(비교 카드는 원본을 모두 조회한 뒤 합친다)."""
        tid = table_card["id"]
        table_id = table_card.get("tableId")
        if not isinstance(table_id, str) or not table_id.strip():
            skipped.append({"cardId": owner_card_id, "reason": "NO_TABLE_ID"})
            return False
        # 제목에 표 ID(숫자)를 넣지 않는다. 메모 출처 이름이 글에 옮겨지면 숫자 검사에 걸리기 때문이다
        titles.setdefault(tid, "표 카드")
        if data_version is None:
            skipped.append({"cardId": owner_card_id, "reason": "NO_DATA_VERSION"})
            if NO_DATA_VERSION_WARNING not in warnings:
                warnings.append(NO_DATA_VERSION_WARNING)
            return False
        if tid not in fetched:
            try:
                cells = sources.tables(ctx, data_version, table_card)
            except CardSkipped as e:
                skipped.append({"cardId": owner_card_id, "reason": e.reason})
                return False
            fetched[tid] = _table_lines(table_card, cells, as_of)
            companies = sorted({c.company for c in cells})
            if companies:
                titles[tid] = "·".join(companies) + " 표 카드"
        return True

    def use_table(table_card: dict[str, Any], *, is_expanded_source: bool = False) -> None:
        tid = table_card["id"]
        if tid not in merged_table_ids:
            merge_table_lines(fetched[tid])
            merged_table_ids.add(tid)
        if is_expanded_source and tid not in expanded_source_ids:
            expanded_source_ids.append(tid)

    for cid in selected_ids:
        card = by_id.get(cid)
        if card is None:
            skipped.append({"cardId": cid, "reason": "CARD_NOT_FOUND"})
            continue
        kind = card.get("kind")
        titles[cid] = KIND_TITLE.get(kind, "카드")

        if kind == "table":
            if fetch_table(card, cid):
                use_table(card)
                used_card_ids.append(cid)
        elif kind in ("compare", "chart"):
            src_ids = [s for s in card.get("sources") or [] if isinstance(s, str)]
            src_cards = [by_id.get(sid) for sid in src_ids]
            # 원본이 하나라도 사라졌으면 비교 카드를 쓰지 않는다. 남은 회사만으로 비교 카드를 펼치면 빠진 쪽을 알 수 없다
            if not src_cards or any(c is None or c.get("kind") != "table" for c in src_cards):
                skipped.append({"cardId": cid, "reason": "SOURCE_MISSING"})
                continue
            # 원본 조회가 하나라도 실패하면(표가 사라짐 등) 성공한 원본도 합치지 않는다. 한 회사 근거만 남기 때문이다.
            # 따로 고른 표 카드는 자기 차례에 합쳐지므로 남는다
            if all([fetch_table(c, cid) for c in src_cards]):
                for c in src_cards:
                    use_table(c, is_expanded_source=True)
                used_card_ids.append(cid)
        elif kind == "doc":
            if str(card.get("docId") or "").startswith("news:"):
                # 뉴스 기사(#611)는 판의 기사라 허용 문서 목록에 없다. 기사 본문을 근거 줄로 펼치는 일은 후속이다
                skipped.append({"cardId": cid, "reason": "NEWS_NOT_SUPPORTED"})
                if NEWS_WARNING not in warnings:
                    warnings.append(NEWS_WARNING)
                continue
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
            # 검토와 같은 규칙(#454): 패널을 build_chart로 다시 계산해 점마다 [dash:…] 근거 줄을 만든다
            args = _chart_args(card.get("panel"))
            if args is None or sources.charts is None:
                skipped.append({"cardId": cid, "reason": "DASH_NOT_SUPPORTED"})
                continue
            if data_version is None:
                skipped.append({"cardId": cid, "reason": "NO_DATA_VERSION"})
                if NO_DATA_VERSION_WARNING not in warnings:
                    warnings.append(NO_DATA_VERSION_WARNING)
                continue
            # 차트 값도 억원으로 받는다. cite의 패널 ID는 카드 값 그대로다
            try:
                spec = sources.charts(ctx, {**args, "unit": "eok"})
            except CardSkipped as e:
                skipped.append({"cardId": cid, "reason": e.reason})
                continue
            # 제목에 기간·숫자를 넣지 않는다(메모 출처 이름이 숫자 검사에 걸리지 않게)
            titles[cid] = f"{args['company']} 대시보드 카드"
            for cite, line in _dash_lines(card, args, spec, as_of).items():
                # _dash_lines는 금액 단위를 십억원으로 적는다. 값은 억원으로 받았으므로 단위 이름만 맞춘다
                unit = UNIT if line.get("unit") == BIL_UNIT else line.get("unit")
                lines[cite] = {**line, "cardId": cid, "unit": unit}
            dash_charts.append(dict(args))
            used_card_ids.append(cid)
        elif kind == "summary":
            # AI 정리 카드를 다시 근거로 쓰면 AI가 쓴 글이 근거가 되는 순환이 생긴다
            skipped.append({"cardId": cid, "reason": "SUMMARY_NOT_SUPPORTED"})
            continue
        else:
            skipped.append({"cardId": cid, "reason": "UNSUPPORTED_KIND"})
            continue

    # 고른 카드에 달린 카드 메모는 근거 줄이 아니라 맥락(memos)으로 넘긴다.
    # 근거를 펼치지 못해 건너뛴 카드의 메모도 사용자가 적은 맥락이므로 넘긴다
    for cid in selected_ids:
        card_memo = (by_id.get(cid, {}).get("memo") or "").strip()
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
        "dash_charts": dash_charts,
    }
