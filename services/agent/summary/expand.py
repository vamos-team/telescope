"""① expand: 고른 캔버스 카드만 근거 줄과 연결로 펼친다(docs/ai/agent-summary.md 6장 ①).

기준 시점 이후의 값과 허용 문서 밖의 문서는 줄을 만들지 않는다. 비어도 다른 자료로 채우지 않는다(K2).
고르지 않은 카드는 읽지 않는다(단, compare/chart 카드의 원본 표는 sources를 따라 펼친다).
메모(메모 카드·카드 메모·선 메모)는 근거가 아니라 넘기지 않는다(#660). 요약 문장은 모두 고른 근거의 cite로 확인한다.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any

from analysis.common import TO_BIL, doc_cite, quarter_end, table_cite
from analysis.nodes.expand import _chart_args, _dash_lines
from analysis.sources import CardSkipped, ChartSource, DocCardSource, TableSource
from job_shell.jobs.pipeline import JobContext, PipelineError

from summary.documents import (
    DART_WARNING,
    DOC_EMPTY_WARNING,
    PUBLIC_KINDS,
    NEWS_SKIPPED_WARNING,
    READ_FAILED,
    READ_FAILED_WARNING,
    TOO_LONG_MESSAGE,
    TOTAL_TEXT_CHARS,
    ORDER,
    NewsSource,
    PublicDocSource,
    news_line,
    public_doc_lines,
    public_title,
    public_kind,
)

MAX_LINES = 300
OPINIONS_TOTAL = 20  # 인사이트에 넘기는 의견 문장 전체 수(문서마다는 documents.OPINIONS_PER_DOC)
UNIT = "억원"
BIL_UNIT = "십억원"
NO_DATA_VERSION_WARNING = "재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다."
EMPTY_EVIDENCE_MESSAGE = "요약할 근거 자료가 없습니다. 표·문서 카드를 골라 주세요."
DASH_WARNING = "다시 계산할 수 없는 대시보드 카드는 근거로 쓰지 못해 요약에서 뺐습니다."
YOY_NO_PRIOR_WARNING = "전년 대비 증감 카드에 전년 값이 없어 증감 없이 그해 값만 근거로 썼습니다."
TOO_MANY_LINES_MESSAGE = "고른 근거가 너무 많습니다. 카드를 줄여 주세요."
EDIT_CONFLICT_WARNING = "같은 공시 셀을 카드마다 다른 값으로 고친 셀은 어느 값인지 정할 수 없어 근거에서 뺐습니다."



@dataclass(frozen=True)
class SummarySources:
    """요약 에이전트에 주입하는 자료 조회 함수(문서 검색은 쓰지 않는다)."""

    tables: TableSource
    doc_card: DocCardSource
    # 대시보드 카드 자료 함수(retrieval `build_chart`). 없으면 대시보드 카드를 DASH_NOT_SUPPORTED로 건너뛴다
    charts: ChartSource | None = None
    # 공용 문서(IR·잠정실적) 원문 자료 함수. 없으면 공용 문서 카드를 PUBLIC_DOC_NOT_SUPPORTED로 건너뛴다
    public_doc: PublicDocSource | None = None
    # 뉴스 기사 하나를 여는 자료 함수(retrieval `get_news_articles`). 없으면 뉴스 카드를 SOURCE_MISSING으로 건너뛴다
    news: NewsSource | None = None


def to_eok(value: float | None, unit: str) -> tuple[float | None, str]:
    """억원으로 바꾼 값(소수 첫째 자리)과 단위. 캔버스 카드 화면과 같은 단위·반올림이다(예: 5,523.1억원).
    모르는 단위(%, 명 등)는 그대로 둔다. 검토(analysis)의 십억원 변환(`to_bil`)과 배수 표를 함께 쓴다."""
    k = TO_BIL.get(unit)
    if k is None:
        return (None if value is None else round(value, 1)), unit
    return (None if value is None else round(value * k * 10, 1)), UNIT


_NUM = r"\d[\d,]*(?:\.\d+)?"
# 글 속 금액: "4,592.8십억원"·"1,234백만원"·"3천억원"·"2,610억 원"·"1,234,567,890원". 조로 적은 금액("2조 1,439억원"·"1조원")은
# 통째로 잡아 그대로 둔다(뒤의 "1,439억원"만 따로 바뀌지 않게). 범위("1,000~2,000백만원", "100억원-200억원")는 통째로 잡아
# 양 끝을 함께 바꾸거나 함께 둔다(한쪽만 바뀐 "1,000~20.0억원"이 나오지 않게)
# ponytail: "원"으로 끝난 금액만 본다("5,000만원"은 그대로 둔다). 새는 표기가 보이면 더한다
_UNITS = r"(?:십억|백만|천억|억|천)"
_PART = rf"(?:{_NUM}\s*조(?:\s*{_NUM}\s*천?\s*억)?|{_NUM}\s*{_UNITS}?)"
MONEY_RE = re.compile(
    rf"(?<![\dA-Za-z.,])(?:(?P<a>{_PART}(?:\s*원)?)(?P<sep>\s*[~\-–]\s*)(?P<b>{_PART}\s*원)|{_PART}\s*원)")
_PART_RE = re.compile(rf"({_NUM})\s*({_UNITS}?)\s*(원?)$")
_TEXT_TO_EOK = {"십억": 10.0, "백만": 0.01, "천억": 1000.0, "억": 1.0, "천": 1e-5, "": 1e-8}


def _part_eok(part: str, unit: str | None = None) -> str | None:
    """금액 하나를 억원 표기로. 조로 적었거나 0.1억원에 못 미치면 None(그대로 둔다).
    unit은 단위를 생략한 범위 앞쪽("1,000~2,000백만원"의 1,000)이 물려받을 단위다."""
    m = _PART_RE.match(part.strip())
    if "조" in part or m is None:
        return None
    own = m[2] or m[3]  # 자기 단위가 있음(억·백만 … 또는 원)
    if not own and unit is None:
        return None
    eok = float(m[1].replace(",", "")) * _TEXT_TO_EOK[m[2] if own else unit]
    return f"{eok:,.1f}{UNIT}" if round(eok, 1) >= 0.1 else None


def text_to_eok(text: str) -> str:
    """문서·기사 글 속 금액을 억원(소수 첫째 자리, 천 단위 쉼표)으로 바꾼 글(#775: 요약의 금액 단위를 하나로).
    "4,592.8십억원" → "45,928.0억원", "1,234,567백만원" → "12,345.7억원". 바꾼 글이 근거 줄이 되므로 확인(④)의 숫자 검사도
    바꾼 값과 대조한다. 조로 적은 금액("2조 1,439억원", "1조원")은 그대로 둔다(owner 결정). 0.1억원에 못 미치는 금액
    (주당 배당금 2,400원, 요금 5천원)과 금액이 아닌 단위(%, 명)도 그대로 둔다.
    범위는 양 끝이 모두 바뀔 때만 바꾼다("1,000~2,000백만원" → "10.0억원~20.0억원"). 한쪽이라도 그대로 둘 금액이면
    (조 표기, 작은 금액, 붙임표 앞의 단위 없는 숫자) 범위 전체를 그대로 둔다."""
    def repl(m: re.Match[str]) -> str:
        if m["b"] is None:
            return _part_eok(m[0]) or m[0]
        hi = _PART_RE.match(m["b"].strip())
        # 단위 없는 앞쪽 숫자는 물결표(~) 범위에서만 뒤쪽 단위를 물려받는다. 붙임표는 범위가 아닐 수 있다("4-2,400억원")
        lo = _part_eok(m["a"], hi[2] if hi and "~" in m["sep"] else None)
        end = _part_eok(m["b"])
        return f"{lo}{m['sep']}{end}" if lo and end else m[0]
    return MONEY_RE.sub(repl, text)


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
            "text": text_to_eok(summary) or info.title,
            "order": ORDER["사내 자료"],
        }
    }
    for i, f in enumerate(info.figures):
        value, unit = to_eok(f.value, f.unit)
        fc = doc_cite(vid, i if f.index is None else f.index)
        out[fc] = {**base, "cite": fc, "label": f.label, "period": f.period, "value": value, "unit": unit, "text": None,
                   "order": ORDER["사내 자료"]}
    return out


def expand(
    ctx: JobContext,
    payload: dict[str, Any],
    sources: SummarySources,
    *,
    max_lines: int = MAX_LINES,
) -> dict[str, Any]:
    """고른 카드만 펼쳐 lines, links, expanded_source_card_ids, skipped, warnings를 반환한다."""
    if ctx.as_of_date is None:
        raise PipelineError("기준 시점이 없어 요약을 만들 수 없습니다.")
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
    skipped: list[dict[str, str]] = []
    warnings: list[str] = []
    used_card_ids: list[str] = []
    expanded_source_ids: list[str] = []
    fetched: dict[str, dict[str, dict[str, Any]]] = {}  # 표 카드 ID → 그 카드의 근거 줄(아직 합치지 않음)
    merged_table_ids: set[str] = set()
    dash_charts: list[dict[str, str]] = []  # 고른 대시보드 카드의 build_chart 인자(차트 허용 목록에 쓴다)
    conflicted: set[str] = set()
    card_cites: dict[str, set[str]] = {}  # 쓴 카드 → 그 카드가 낸 cite(인용되지 않은 카드를 가리는 데 쓴다, verify)
    doc_text = 0  # 고른 문서·뉴스 글자 합(TOTAL_TEXT_CHARS)
    filtered = 0  # 펼칠 때 뺀 의견 문장 수
    opinion_lines: dict[str, list[str]] = {}  # 인사이트에만 넘기는 의견 문장(cite → 문장, 전체 OPINIONS_TOTAL개)
    truncated: list[dict[str, Any]] = []

    def skip(cid: str, reason: str, warning: str | None = None) -> None:
        skipped.append({"cardId": cid, "reason": reason})
        if warning and warning not in warnings:
            warnings.append(warning)

    def add_doc_lines(cid: str, added: dict[str, dict[str, Any]], opinions: dict[str, list[str]] | None = None) -> None:
        nonlocal doc_text
        # 문서·기사 글의 금액은 억원으로 바꿔 넘긴다(본문·인사이트·숫자 검사가 모두 이 글을 쓴다)
        added = {c: {**ln, "text": text_to_eok(ln["text"])} if ln.get("text") else ln for c, ln in added.items()}
        opinions = {c: [text_to_eok(t) for t in ts] for c, ts in (opinions or {}).items()}
        lines.update(added)
        card_cites[cid] = set(added)
        doc_text += sum(len(ln.get("text") or "") for ln in added.values())
        used_card_ids.append(cid)
        for cite, sentences in (opinions or {}).items():
            room = OPINIONS_TOTAL - sum(map(len, opinion_lines.values()))
            if room <= 0:
                break
            opinion_lines[cite] = sentences[:room]
            doc_text += sum(map(len, opinion_lines[cite]))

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

        if kind == "table":
            if fetch_table(card, cid):
                use_table(card)
                used_card_ids.append(cid)
                card_cites[cid] = set(fetched[card["id"]])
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
                card_cites[cid] = set().union(*(fetched[c["id"]] for c in src_cards))
        elif kind == "doc":
            doc_id = str(card.get("docId") or "")
            if doc_id.startswith("news:"):
                # 뉴스 기사(#611)는 판의 기사라 허용 문서 목록에 없다
                if sources.news is None:
                    skip(cid, "SOURCE_MISSING")
                    continue
                try:
                    article = sources.news(ctx, doc_id.removeprefix("news:"))
                except CardSkipped as e:
                    skip(cid, e.reason, NEWS_SKIPPED_WARNING)
                    continue
                if article.published_date > as_of:
                    skip(cid, "NEWS_AFTER_AS_OF")
                    continue
                got = news_line(card, article)
                filtered += got.filtered
                if not got.lines:
                    skip(cid, "NEWS_NO_FACT", got.warnings[0])
                    continue
                add_doc_lines(cid, got.lines, got.opinions)
                continue
            doc = allowed.get(card.get("docId"))
            if doc is None:
                skipped.append({"cardId": cid, "reason": "DOC_NOT_ALLOWED"})
                continue
            kind_of_doc = public_kind(doc)
            if kind_of_doc is not None:
                # 공용 문서(#660): IR·잠정실적은 쪽·절마다 근거 줄. 정기공시(dart)는 길고 요약이 AI 글이라 아직 쓰지 않는다
                if kind_of_doc == "dart":
                    skip(cid, "DART_NOT_SUPPORTED", DART_WARNING)
                    continue
                if kind_of_doc not in PUBLIC_KINDS or sources.public_doc is None:
                    skip(cid, "PUBLIC_DOC_NOT_SUPPORTED")
                    continue
                if date.fromisoformat(str(doc["published_date"])) > as_of:
                    skip(cid, "DOC_AFTER_AS_OF")
                    continue
                try:
                    body = sources.public_doc(ctx, doc)
                except CardSkipped as e:
                    skip(cid, e.reason, READ_FAILED_WARNING if e.reason == READ_FAILED else None)
                    continue
                title = public_title(card, doc)
                got = public_doc_lines(card, doc, body, title=title, as_of=as_of)
                filtered += got.filtered
                if not got.lines:
                    skip(cid, "DOC_EMPTY", DOC_EMPTY_WARNING)
                    continue
                warnings.extend(w for w in got.warnings if w not in warnings)
                if got.truncated:
                    truncated.append(got.truncated)
                add_doc_lines(cid, got.lines, got.opinions)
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
            add_doc_lines(cid, _doc_lines(card, vid, info, published))
            if getattr(info, "skipped_figures", 0):
                warnings.append(f"{info.title}의 수치 {info.skipped_figures}개는 값이 없거나 형식이 맞지 않아 뺐습니다.")
        elif kind == "memo":
            # 메모는 사용자의 관점이지 근거가 아니다. 요약 칸에 cite 없는 문장을 두지 않으므로 넘기지 않는다(#660)
            skipped.append({"cardId": cid, "reason": "MEMO_NOT_USED"})
            continue
        elif kind == "dash":
            # 검토와 같은 규칙(#454): 패널을 build_chart로 다시 계산해 점마다 [dash:…] 근거 줄을 만든다
            args = _chart_args(card.get("panel"))
            if args is None or sources.charts is None:
                skipped.append({"cardId": cid, "reason": "DASH_NOT_SUPPORTED"})
                if DASH_WARNING not in warnings:
                    warnings.append(DASH_WARNING)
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
            card_cites[cid] = set()
            dash_lines = _dash_lines(card, args, spec, as_of)
            # 전년 대비 증감은 compute가 이웃한 해끼리 계산한다. 판에 한 해만 있으면 계산할 짝이 없다
            years = defaultdict(set)
            for line in dash_lines.values():
                if line.get("value") is not None:
                    years[line["label"]].add(str(line["period"]))
            if args["kind"] == "yoy_heat" and not any(len(y) > 1 for y in years.values()) \
                    and YOY_NO_PRIOR_WARNING not in warnings:
                warnings.append(YOY_NO_PRIOR_WARNING)
            for cite, line in dash_lines.items():
                # _dash_lines는 금액 단위를 십억원으로 적는다. 값은 억원으로 받았으므로 단위 이름만 맞춘다
                unit = UNIT if line.get("unit") == BIL_UNIT else line.get("unit")
                lines[cite] = {**line, "cardId": cid, "unit": unit}
                card_cites[cid].add(cite)
            dash_charts.append(dict(args))
            used_card_ids.append(cid)
        elif kind == "summary":
            # AI 요약 카드를 다시 근거로 쓰면 AI가 쓴 글이 근거가 되는 순환이 생긴다
            skipped.append({"cardId": cid, "reason": "SUMMARY_NOT_SUPPORTED"})
            continue
        elif kind == "analyst_view":
            # 애널리스트 의견 카드(#656)도 AI가 쓴 글이다. 근거로 쓰지 않는다
            skipped.append({"cardId": cid, "reason": "ANALYST_VIEW_NOT_SUPPORTED"})
            continue
        else:
            skipped.append({"cardId": cid, "reason": "UNSUPPORTED_KIND"})
            continue

    active_ids = set(selected_ids) | set(expanded_source_ids)
    links: list[dict[str, Any]] = []
    for link in all_links:
        src, tgt = link.get("source"), link.get("target")
        if src in active_ids and tgt in active_ids:
            # 선 메모는 넘기지 않는다. 연결은 이어진 카드의 사실을 같은 문단에 묶는 데만 쓴다
            links.append({"source": src, "target": tgt})

    if len(lines) > max_lines:
        raise PipelineError(TOO_MANY_LINES_MESSAGE)
    if doc_text > TOTAL_TEXT_CHARS:
        raise PipelineError(TOO_LONG_MESSAGE)
    if not lines:
        raise PipelineError(EMPTY_EVIDENCE_MESSAGE)

    return {
        "lines": lines,
        "links": links,
        "used_card_ids": used_card_ids,
        "expanded_source_card_ids": expanded_source_ids,
        "skipped": skipped,
        "warnings": warnings,
        "dash_charts": dash_charts,
        "card_cites": card_cites,
        "filtered_doc_sentences": filtered,
        "opinion_lines": opinion_lines,
        "truncated_docs": truncated,
    }
