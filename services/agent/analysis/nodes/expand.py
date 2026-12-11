"""① expand: 캔버스 카드를 근거 줄·메모 문장으로 펼친다(설계 문서 6장 ①).

기준 시점 이후의 값과 허용 문서 밖의 문서는 줄을 만들지 않는다. 비어도 다른 자료로 채우지 않는다(K4).
"""

from datetime import date
from typing import Any
from urllib.parse import quote

from analysis import companies
from analysis.common import UNIT, doc_cite, quarter_end, sentences, table_cite, to_bil, year_ago
from analysis.sources import CardSkipped, Sources
from analysis.state import AnalysisState

KIND_TITLE = {"table": "표 카드", "compare": "비교 카드", "chart": "시각화 카드", "dash": "대시보드 카드", "memo": "메모 카드", "doc": "문서 카드"}
NO_DATA_VERSION_WARNING = "재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다."
NO_PUBLIC_DOC_WARNING = "허용된 공용 문서가 없어 문서 검색 없이 캔버스 카드만 근거로 썼습니다."
NO_EMBED_WARNING = "데이터 판에 문서 임베딩 모델이 없어 문서 검색 없이 캔버스 카드만 근거로 썼습니다."


# build_chart가 그리는 프리셋(docs/ai/visualization.md 4장). 둘러보기의 나머지 패널은 건너뛴다
CHART_KINDS = frozenset({"kpis", "perf_combo", "margin_lines", "growth_rev_op", "stab_ratios", "bs_le", "cf_act",
                         "capex_combo", "peer_opm", "yoy_heat"})
# 분기를 그리는 프리셋. 나머지는 화면 둘러보기가 연간 전용이라 패널 ID가 q여도 연간으로 계산한다(#453과 같은 규칙)
QUARTER_KINDS = frozenset({"perf_combo", "margin_lines", "growth_rev_op"})
ENCODE_SAFE = "!~*'()"  # encodeURIComponent가 그대로 두는 문자(quote 기본 안전 문자 외)
CHART_COMPANIES = frozenset({"SKT", "KT", "LGU+"})


def chart_companies() -> frozenset[str]:
    """차트를 그릴 수 있는 회사: 상장 3사와 요청의 새 상장사(#917)."""
    return CHART_COMPANIES | frozenset(companies.names((), listed_only=True))

CHART_BASIS = {"consolidated": "연결", "separate": "별도"}
# 계열 이름 → 계정 태그(retrieval METRICS ID). 비율·증감은 분자 계정을 단다
SERIES_TAGS = {
    "매출": ["rev"], "매출 성장률": ["rev"], "영업이익": ["op"], "영업이익률": ["op"], "영업이익 성장률": ["op"],
    "당기순이익": ["ni"], "순이익률": ["ni"], "부채비율": ["L"], "부채총계": ["L"], "자본총계": ["E"],
    "유동비율": ["curA"], "CapEx": ["capex"], "영업활동": ["cfo"], "투자활동": ["cfi"], "재무활동": ["cff"],
    "FCF": ["cfo", "capex"], "유형자산 감가상각비": ["ppeDep"], "CapEx/유형자산 감가상각비": ["capex", "ppeDep"],
    "영업활동 현금흐름": ["cfo"], "자산총계": ["A"], "현금및현금성자산": ["cash"],
}


def _within(as_of: date, published: date, period: str | None) -> bool:
    return published <= as_of and (period is None or quarter_end(period) <= as_of)


def _chart_args(panel: Any) -> dict[str, str] | None:
    """패널 ID `v2:{kind}:{company}:{period}:{basis}:{unit}` → build_chart 인자. 프리셋 밖이면 None.
    단위는 패널 값이 아니라 결과 기본 단위(십억원)로 계산한다. cite의 패널 ID는 카드 값 그대로 쓴다."""
    parts = panel.split(":") if isinstance(panel, str) else []
    if len(parts) != 6 or parts[0] != "v2":
        return None
    _, kind, company, period, basis, unit = parts
    if (kind not in CHART_KINDS or company not in chart_companies() or period not in ("y", "q") or basis not in CHART_BASIS
            or unit not in ("eok", "bil", "tril")):
        return None
    return {"kind": kind, "company": company, "period": period if kind in QUARTER_KINDS else "y", "basis": basis,
            "unit": "bil"}


def dash_cite(panel: str, series: str, label: str) -> str:
    """`[dash:{패널 ID}#{계열 이름}@{기간 라벨}]`. 계열 이름은 프론트 dashCite처럼 encodeURIComponent로 인코딩하고,
    기간 라벨은 ChartSpec labels 원문(`2025`, `2025Q3`)이다. 화면과 agent의 스펙이 기준 시점에 따라 기간 수가 달라도
    같은 기간을 가리키게 열 번호가 아니라 라벨을 쓴다."""
    return f"[dash:{panel}#{quote(series, safe=ENCODE_SAFE)}@{label}]"


def _period_end(label: str) -> date:
    """'2025' → 2025-12-31, '2025Q3' → 2025-09-30."""
    return quarter_end(label if "Q" in label else f"{label}Q4")


def _dash_lines(card: dict[str, Any], args: dict[str, str], spec: dict[str, Any], as_of: date) -> dict[str, dict[str, Any]]:
    """ChartSpec의 점 → 근거 줄. 값은 retrieval이 계산한 값 그대로다(소수 첫째 자리만 맞춘다).
    값이 없거나, 접수일이 없거나, 기준 시점 이후 공시·기간인 점은 줄을 만들지 않는다.
    `cells`는 점의 공시 표 셀 근거, `group`은 실제로 조회한 차트(build_chart 인자)다. judge가 같은 원본 값을 독립 근거로
    두 번 세지 않게 쓴다(셀 근거가 없는 점은 차트로 가른다)."""
    peers = spec["kind"] == "peer_opm"
    group = "chart:" + ":".join(args[k] for k in ("kind", "company", "period", "basis"))
    out: dict[str, dict[str, Any]] = {}
    for s in spec["series"]:
        # peer_opm은 계열 이름이 회사 이름이고 값은 모두 영업이익률이다
        label = "영업이익률" if peers else s["name"]
        unit = "%" if s["format"] == "percent" else UNIT
        for period, pt in zip(spec["labels"], s["points"]):
            if pt["value"] is None or not pt.get("published_date"):
                continue
            if not _within(as_of, date.fromisoformat(pt["published_date"]), None) or _period_end(period) > as_of:
                continue
            cite = dash_cite(card["panel"], s["name"], period)
            out[cite] = {
                "cite": cite, "cardIds": [card["id"]], "source": "공시", "company": s["company"],
                "tags": list(SERIES_TAGS.get(label, [])), "label": label, "period": period,
                "value": round(pt["value"], 1), "unit": unit, "edited": False, "text": None,
                "publishedDate": pt["published_date"], "basis": CHART_BASIS[spec["basis"]], "change": None,
                "group": group, "cells": list(pt.get("cites") or []),
            }
    return out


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
        orig_value, orig_unit = to_bil(cell.value, cell.unit)
        if orig_value is None and not edited:
            continue  # 값 없는 머리 행
        card_edits: dict[str, dict[str, Any]] = {}
        if edited:
            edit_val, edit_unit = to_bil(edit_value, cell.unit)
            card_edits[card["id"]] = {"value": edit_val, "unit": edit_unit}
            value, unit = (edit_val, edit_unit) if orig_value is None else (orig_value, orig_unit)
        else:
            value, unit = orig_value, orig_unit
        cite = table_cite(card["tableId"], cell.row, cell.col)
        out[cite] = {
            "cite": cite, "cardIds": [card["id"]], "cardEdits": card_edits, "source": "공시", "company": cell.company,
            "tags": [cell.tag] if cell.tag else [], "label": cell.label, "period": cell.period,
            "value": value, "unit": unit, "edited": False, "text": None,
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
        line["changePrevCite"] = prev["cite"]


def _doc_lines(card: dict[str, Any], vid: str, info, published: date) -> dict[str, dict[str, Any]]:
    base = {"cardIds": [card["id"]], "source": info.source, "company": info.company, "tags": list(info.tags),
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


def _merge_lines(lines: dict[str, dict[str, Any]], added: dict[str, dict[str, Any]]) -> None:
    """같은 cite의 근거 줄을 덮어쓰지 않고 소속 카드 ID(`cardIds`)와 카드별 수정값(`cardEdits`)을 모은다(#459)."""
    for cite, line in added.items():
        existing = lines.get(cite)
        if existing is None:
            lines[cite] = line
            continue
        card_ids = list(dict.fromkeys([*existing.get("cardIds", ()), *line.get("cardIds", ())]))
        merged = {**existing, "cardIds": card_ids}
        if existing.get("cardEdits") or line.get("cardEdits"):
            merged["cardEdits"] = {**(existing.get("cardEdits") or {}), **(line.get("cardEdits") or {})}
        if merged.get("raw") is None and line.get("raw") is not None:
            merged["raw"] = line["raw"]
            merged["value"] = line["value"]
            merged["unit"] = line["unit"]
        if merged.get("change") is None and line.get("change") is not None:
            merged["change"] = line["change"]
            if "changePrevCite" in line:
                merged["changePrevCite"] = line["changePrevCite"]
        lines[cite] = merged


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
    scope_cards: list[dict[str, Any]] = []
    warnings: list[str] = []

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
            _merge_lines(lines, _table_lines(card, cells, as_of))
        elif kind == "doc":
            doc = allowed.get(card.get("docId"))
            if doc is None:
                skipped.append({"cardId": cid, "reason": "DOC_NOT_ALLOWED"})
                continue
            if doc.get("doc_version"):
                # 공용 문서 카드는 근거 줄·주장을 만들지 않는다. 이어진 주장의 문서 검색을 이 문서로 좁히는 범위 카드다
                titles[cid]["title"] = f"공용 문서 {doc['document_id']}"
                scope_cards.append({"cardId": cid, "versionId": doc["document_version_id"]})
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
            _merge_lines(lines, _doc_lines(card, vid, info, published))
            if info.skipped_figures:
                warnings.append(f"{info.title}의 수치 {info.skipped_figures}개는 값이 없거나 형식이 맞지 않아 뺐습니다.")
            summary = (info.summary or "").strip()
            title_only = not summary or summary == info.title.strip()
            first = sentences(info.title if title_only else summary)
            doc_cards.append({"cardId": cid, "source": info.source, "company": info.company, "title": info.title,
                              "sentence": first[0] if first else info.title, "titleOnly": title_only,
                              "tags": list(info.tags), "versionId": vid})
        elif kind == "dash":
            args = _chart_args(card.get("panel"))
            if args is None or sources.charts is None:
                skipped.append({"cardId": cid, "reason": "DASH_NOT_SUPPORTED"})
                continue
            if data_version is None:
                skipped.append({"cardId": cid, "reason": "NO_DATA_VERSION"})
                continue
            try:
                spec = sources.charts(ctx, args)
            except CardSkipped as e:
                skipped.append({"cardId": cid, "reason": e.reason})
                continue
            titles[cid]["title"] = f"대시보드 카드 {spec['title']}"
            _merge_lines(lines, _dash_lines(card, args, spec, as_of))

    # 문서 검색이 실제로 꺼지는 두 경우만 알린다(search가 같은 조건으로 검색을 건너뛴다).
    # AnalysisJobRequest는 임베딩 없는 판에 공용 문서를 함께 보내지 못하므로 판·임베딩 유무를 먼저 본다
    if ctx.data_version is None or not ctx.data_version.embed:
        warnings.append(NO_EMBED_WARNING)
    elif not ctx.allowed_document_keys:
        warnings.append(NO_PUBLIC_DOC_WARNING)
    memo_sentences = _memo_sentences(cards, links, titles)
    return {"lines": lines, "cards": titles, "memo_sentences": memo_sentences, "doc_cards": doc_cards,
            "scope_cards": scope_cards, "skipped": skipped, "warnings": warnings}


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
