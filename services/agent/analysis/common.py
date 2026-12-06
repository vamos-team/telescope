"""여러 노드가 함께 쓰는 계산. 단위 변환과 날짜 비교는 코드가 한다(K7)."""

import calendar
import re
from datetime import date

UNIT = "십억원"
# 표 단위 → 십억원 배수. 모르는 단위는 바꾸지 않는다
TO_BIL = {"원": 1e-9, "천원": 1e-6, "백만원": 1e-3, "억원": 0.1, "십억원": 1.0, "조원": 1000.0}

_SENTENCE_RE = re.compile(r"(?<=[.!?。])\s+|\n+")


def to_bil(value: float | None, unit: str) -> tuple[float | None, str]:
    """십억원으로 바꾼 값(소수 첫째 자리)과 단위. 모르는 단위는 그대로 둔다."""
    if value is None:
        return None, unit if unit not in TO_BIL else UNIT
    k = TO_BIL.get(unit)
    if k is None:
        return round(value, 1), unit
    return round(value * k, 1), UNIT


def quarter_end(period: str) -> date:
    """'2026Q1' → 2026-03-31."""
    year, q = int(period[:4]), int(period[-1])
    month = q * 3
    return date(year, month, calendar.monthrange(year, month)[1])


def year_ago(period: str) -> str:
    """'2026Q1' → '2025Q1'."""
    return f"{int(period[:4]) - 1}{period[4:]}"


def quarter_label(period: str) -> str:
    """'2026Q1' → '1Q26'."""
    return f"{period[-1]}Q{period[2:4]}"


def sentences(text: str | None) -> list[str]:
    return [s.strip() for s in _SENTENCE_RE.split(text or "") if s.strip()]


def fmt(value: float) -> str:
    return f"{value:,.1f}"


def table_cite(table_id: str, row: int, col: int) -> str:
    return f"[{table_id}#r{row}c{col}]"


def doc_cite(version_id: str, figure: int | None = None) -> str:
    return f"[doc:{version_id}]" if figure is None else f"[doc:{version_id}#f{figure}]"


def evidence_label(line: dict) -> str:
    """결과에 보일 근거 이름. 숫자는 근거 줄 값을 그대로 쓴다(LLM이 쓴 값을 쓰지 않는다)."""
    if line.get("value") is None:
        return line["label"]
    head = f"{line['company']} {line['label']}" if line.get("company") else line["label"]
    return f"{head} {fmt(line['value'])}{line['unit']}"


def overall_verdict(verdicts: list[str]) -> str:
    """부족이 하나라도 있거나 주장이 없으면 부족, 보통이 있으면 보통, 모두 충분이면 충분(write.md 1절)."""
    if not verdicts or "부족" in verdicts:
        return "부족"
    return "보통" if "보통" in verdicts else "충분"


def company_ok(claim_company: str | None, line_company: str | None) -> bool:
    """주장 회사가 있으면 그 회사 값만. SKB 주장은 SKT 연결 값을 포함한다(화면 목업과 같다)."""
    if not claim_company:
        return True
    return line_company == claim_company or (claim_company == "SKB" and line_company == "SKT")


def resolve_line(
    line: dict,
    *,
    card_id: str | None = None,
    near: set[str] | None = None,
    lines: dict[str, dict] | None = None,
) -> dict:
    """같은 cite를 여러 카드가 공유할 때, 대상 카드(또는 주장과 가까운 카드)의 수정값을 적용한 줄을 돌려준다(#459).

    전년 비교 셀(`changePrevCite`)이 대상 카드에서 수정된 경우 다른 카드의 원본 증감(`change`)을 제거한다.
    """
    edits: dict[str, dict] = line.get("cardEdits") or {}
    resolved = line
    if edits:
        card_ids = line.get("cardIds") or []
        if card_id and card_id in edits:
            e = edits[card_id]
            resolved = {**line, "value": e["value"], "unit": e["unit"], "edited": True, "change": None}
        elif card_id and card_id in card_ids:
            resolved = {**line, "edited": False}
        elif near and (near_owners := sorted(cid for cid in card_ids if cid in near)):
            edited_near = [cid for cid in near_owners if cid in edits]
            if edited_near:
                e = edits[edited_near[0]]
                resolved = {**line, "value": e["value"], "unit": e["unit"], "edited": True, "change": None}
            else:
                resolved = {**line, "edited": False}
        elif card_ids and all(cid in edits for cid in card_ids):
            e = edits[sorted(edits)[0]]
            resolved = {**line, "value": e["value"], "unit": e["unit"], "edited": True, "change": None}
        else:
            resolved = {**line, "edited": False}
    prev_cite = resolved.get("changePrevCite")
    if lines and resolved.get("change") is not None and prev_cite and prev_cite in lines:
        if resolve_line(lines[prev_cite], card_id=card_id, near=near).get("edited"):
            resolved = {**resolved, "change": None}
    return resolved
