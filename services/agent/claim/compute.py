"""② compute: 고른 카드의 근거 줄에서 숫자 계산(기간 간 증감·증감률, 회사 간 차이)을 수행한다.

모든 계산과 단위 변환은 코드가 담당한다(K4). 3개월 값과 누적 값을 섞지 않는다.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from analysis.common import fmt, quarter_label, table_cite, to_bil

MAX_PERIOD_FACTS = 20
MAX_COMPANY_FACTS = 15


def _pct(prv: float, cur: float) -> str:
    p = (cur - prv) / abs(prv) * 100
    return f"{'+' if p >= 0 else ''}{p:.1f}%"


def _signed(val: float) -> str:
    return f"{'+' if val >= 0 else ''}{fmt(val)}"


def _base_col(
    table_id: str,
    row: int,
    others: list[int],
    cur: dict[str, Any],
    lines: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """증감 기준 열 선택: 기간 길이(months)와 단위(unit)가 같고 기간이 다른 첫 열."""
    for col in others:
        prv = lines.get(table_cite(table_id, row, col))
        if (
            prv
            and prv["value"] is not None
            and prv["value"] != 0
            and prv["unit"] == cur["unit"]
            and prv.get("months") == cur.get("months")
            and prv["period"] != cur["period"]
        ):
            return prv
    return None


def _diff_and_pct(prv: dict[str, Any], cur: dict[str, Any]) -> tuple[float, float, str]:
    """반올림 전 원본값(raw, rawUnit)이 같으면 원본값으로 증감·증감률을 계산한다(#434)."""
    if (
        prv.get("raw") is not None
        and cur.get("raw") is not None
        and prv.get("rawUnit") == cur.get("rawUnit")
        and prv["raw"] != 0
    ):
        raw_diff = cur["raw"] - prv["raw"]
        diff_bil = to_bil(raw_diff, cur["rawUnit"])[0]
        diff = diff_bil if diff_bil is not None else round(cur["value"] - prv["value"], 1)
        ratio = abs(raw_diff / prv["raw"])
        return diff, ratio, _pct(prv["raw"], cur["raw"])
    diff = round(cur["value"] - prv["value"], 1)
    ratio = abs((cur["value"] - prv["value"]) / prv["value"])
    return diff, ratio, _pct(prv["value"], cur["value"])


def compute(
    lines: dict[str, dict[str, Any]],
    cards: list[dict[str, Any]],
    active_table_ids: set[str],
) -> list[dict[str, Any]]:
    """기간 간 증감·증감률과 회사 간 차이를 계산해 facts 목록을 돌려준다."""
    period_moves: list[tuple[float, dict[str, Any]]] = []
    for card in cards:
        if card.get("kind") != "table" or card.get("id") not in active_table_ids:
            continue
        cols = card.get("cols") or []
        table_id = card.get("tableId")
        if len(cols) < 2 or not table_id:
            continue
        vcol = card.get("vcol") if card.get("vcol") in cols else cols[0]
        others = [c for c in cols if c != vcol]
        for row in card.get("rows") or []:
            cur = lines.get(table_cite(table_id, row, vcol))
            if not cur or cur["value"] is None:
                continue
            prv = _base_col(table_id, row, others, cur, lines)
            if prv is None:
                continue
            diff, ratio, pct = _diff_and_pct(prv, cur)
            latest = max((cur, prv), key=lambda x: x["publishedDate"])
            text = (
                f"{cur['company']} {cur['label']}: {quarter_label(prv['period'])} {fmt(prv['value'])} → "
                f"{quarter_label(cur['period'])} {fmt(cur['value'])}{cur['unit']} "
                f"(증감 {_signed(diff)}{cur['unit']}, {pct})"
            )
            period_moves.append(
                (
                    ratio,
                    {
                        "text": text,
                        "cite": latest["cite"],
                        "value": diff,
                        "unit": cur["unit"],
                        "publishedDate": latest["publishedDate"],
                    },
                )
            )

    period_moves.sort(key=lambda m: m[0], reverse=True)
    facts = [m for _, m in period_moves[:MAX_PERIOD_FACTS]]

    # 같은 표준 계정(tag) · 기간 · 기간 길이 · 연결/별도 · 단위를 가진 회사 간 차이
    buckets: dict[tuple[Any, ...], dict[str, dict[str, Any]]] = defaultdict(dict)
    for line in lines.values():
        # 비율(%)끼리의 차이는 %p라 단위 표기가 틀리므로 회사 간 차이를 만들지 않는다
        if line.get("source") != "공시" or line.get("value") is None or line.get("unit") == "%":
            continue
        tags = line.get("tags") or []
        if not tags or not line.get("company") or not line.get("period"):
            continue
        key = (tags[0], line["period"], line.get("months"), line.get("basis"), line.get("unit"))
        # 같은 회사가 여러 번 나오면 최신 공시 값 사용
        prev_line = buckets[key].get(line["company"])
        if prev_line is None or line["publishedDate"] > prev_line["publishedDate"]:
            buckets[key][line["company"]] = line

    company_diffs: list[tuple[float, dict[str, Any]]] = []
    for (_, period, _, _, unit), by_company in buckets.items():
        if len(by_company) < 2:
            continue
        ordered = sorted(by_company.values(), key=lambda x: x["value"], reverse=True)
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                hi, lo = ordered[i], ordered[j]
                if (
                    hi.get("raw") is not None
                    and lo.get("raw") is not None
                    and hi.get("rawUnit") == lo.get("rawUnit")
                ):
                    diff_bil = to_bil(hi["raw"] - lo["raw"], hi["rawUnit"])[0]
                    diff = diff_bil if diff_bil is not None else round(hi["value"] - lo["value"], 1)
                else:
                    diff = round(hi["value"] - lo["value"], 1)
                latest = max((hi, lo), key=lambda x: x["publishedDate"])
                text = (
                    f"{quarter_label(period)} {hi['label']} 회사 간 비교: "
                    f"{hi['company']} {fmt(hi['value'])}{unit} vs {lo['company']} {fmt(lo['value'])}{unit} "
                    f"(차이 {fmt(diff)}{unit})"
                )
                company_diffs.append(
                    (
                        abs(diff),
                        {
                            "text": text,
                            "cite": latest["cite"],
                            "value": diff,
                            "unit": unit,
                            "publishedDate": latest["publishedDate"],
                        },
                    )
                )

    company_diffs.sort(key=lambda m: m[0], reverse=True)
    facts.extend(m for _, m in company_diffs[:MAX_COMPANY_FACTS])
    return facts
