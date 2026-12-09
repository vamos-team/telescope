"""② compute: 고른 카드의 근거 줄에서 숫자 계산(기간 간 증감·증감률, 회사 간 차이)을 수행한다.

모든 계산과 단위 변환은 코드가 담당한다(K4). 3개월 값과 누적 값을 섞지 않는다.
사실마다 계산에 쓴 근거 cite(`inputs`)와 종류(`kind`)를 남긴다. ④ verify가 항목의 cite로 쓸 수 있는 사실을 가른다.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from analysis.common import fmt, table_cite

from summary.expand import to_eok

MAX_PERIOD_FACTS = 20
MAX_COMPANY_FACTS = 15
# 주석 표(`{접수번호}:D8xxxxx`·`U8xxxxx`)의 셀. 같은 XBRL 개념을 부문·관계 등 차원 멤버별 행으로 펼치는데,
# 근거 줄에는 차원 정보가 없어 한 회사의 부문 값과 다른 회사의 전체 값이 같은 계정으로 묶일 수 있다
NOTE_TABLE_CITE_RE = re.compile(r"^\[\d+:[DU]8\d")
# 전년 대비 증감 대시보드 카드의 근거 줄(analysis `_dash_lines`의 group이 `chart:{kind}:…`)
YOY_GROUP = "chart:yoy_heat:"


def period_text(period: str, months: int | None = 3) -> str:
    """사용자에게 보이는 기간 표기(#660). 사실 글·LLM 입력·검사 허용 글·근거 이름이 모두 이 함수를 쓴다.
    `months`는 표 열의 기간 길이다: 3 → '2025년 4분기', 4분기 끝 12 → '2025년'(사업보고서 연간 값),
    6·9 등 → '2025년 3분기 누적', None(재무상태표 시점) → '2025년 4분기 말'. 연도 라벨 '2025'(대시보드 연간 점)는 '2025년'."""
    if "Q" not in period:
        return f"{period}년"
    year, q = period[:4], period[-1]
    if months == 12 and q == "4":
        return f"{year}년"
    suffix = {3: "", None: " 말"}.get(months, " 누적")
    return f"{year}년 {q}분기{suffix}"


def line_period(line: dict[str, Any]) -> str:
    """근거 줄의 기간 표기. `months`가 없는 줄(대시보드 점·문서 수치)은 3개월 값으로 본다. 표 셀의 None은 시점 값이다."""
    return period_text(str(line["period"]), line.get("months", 3))


def _signed(val: float) -> str:
    return f"{'+' if val >= 0 else ''}{fmt(val)}"


def _base_col(
    table_id: str,
    row: int,
    others: list[int],
    cur: dict[str, Any],
    lines: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """증감 기준 열 선택: 기간 길이(months)와 단위(unit)가 같고 기간이 다른 첫 열.
    0인 값도 기준으로 쓴다. 반올림한 표시 값이 0이어도 원래 값으로는 증감이 있을 수 있기 때문이다."""
    for col in others:
        prv = lines.get(table_cite(table_id, row, col))
        if (
            prv
            and prv["value"] is not None
            and prv["unit"] == cur["unit"]
            and prv.get("months") == cur.get("months")
            and prv["period"] != cur["period"]
        ):
            return prv
    return None


def _diff_and_pct(prv: dict[str, Any], cur: dict[str, Any]) -> tuple[float, float, str | None]:
    """(억원 증감, 정렬용 변화율, 증감률 표기). 원래 값(raw)이 있으면 그것으로 계산한다(#434).
    분모(기준 값)가 실제로 0이면 증감률은 없고(None), 정렬에서는 가장 큰 변화로 본다."""
    if prv.get("raw") is not None and cur.get("raw") is not None and prv.get("rawUnit") == cur.get("rawUnit"):
        base, now = prv["raw"], cur["raw"]
        diff = to_eok(now - base, cur["rawUnit"])[0]
        if diff is None:
            diff = round(cur["value"] - prv["value"], 1)
    else:
        base, now = prv["value"], cur["value"]
        diff = round(now - base, 1)
    if base == 0:
        return diff, float("inf") if now != base else 0.0, None
    p = (now - base) / abs(base) * 100
    return diff, abs(p) / 100, f"{'+' if p >= 0 else ''}{p:.1f}%"


def _account_key(line: dict[str, Any]) -> tuple[Any, ...] | None:
    """회사 간 비교에서 같은 계정으로 볼 열쇠. 표는 표준 계정 태그 전체, 대시보드 점은 계열 이름까지 같아야 한다.
    대시보드의 FCF(cfo·capex)와 영업활동 현금흐름(cfo)처럼 첫 태그만 같은 계열을 섞지 않기 위해서다."""
    tags = tuple(line.get("tags") or ())
    if not tags:
        return None
    if str(line.get("cite", "")).startswith("[dash:"):
        return ("dash", line.get("label"), tags)
    return ("table", tags)


def compute(
    lines: dict[str, dict[str, Any]],
    cards: list[dict[str, Any]],
    active_table_ids: set[str],
) -> list[dict[str, Any]]:
    """기간 간 증감·증감률과 회사 간 차이를 계산해 facts 목록을 돌려준다."""
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []  # (기준, 비교) 근거 줄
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
            if prv is not None:
                pairs.append((prv, cur))

    # 전년 대비 증감 대시보드 카드(yoy_heat): 계열마다 가장 늦은 해를 그 전해와 견준다
    yoy: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for line in lines.values():
        if str(line.get("group", "")).startswith(YOY_GROUP) and line.get("value") is not None:
            yoy[(line["group"], line["label"])][str(line["period"])] = line
    for by_year in yoy.values():
        cur = by_year[max(by_year)]
        prv = by_year.get(str(int(cur["period"]) - 1))
        if prv is not None:
            pairs.append((prv, cur))

    period_moves: list[tuple[tuple[bool, float], dict[str, Any]]] = []
    for prv, cur in pairs:
        unit = cur["unit"]
        if unit == "%":
            # 비율끼리의 증감은 %p 차이다. 비율의 변화율(+206.7%)은 쓰지 않는다
            diff, unit, pct = round(cur["value"] - prv["value"], 1), "%p", None
            ratio = abs(diff) / 100
        else:
            diff, ratio, pct = _diff_and_pct(prv, cur)
        latest = max((cur, prv), key=lambda x: x["publishedDate"])
        change = f"증감 {_signed(diff)}{unit}" + (f", {pct}" if pct else "")
        text = (
            f"{cur['company']} {cur['label']}: {line_period(prv)} {fmt(prv['value'])} → "
            f"{line_period(cur)} {fmt(cur['value'])}{cur['unit']} ({change})"
        )
        # 전년 대비 증감 카드의 사실은 그 카드를 고른 이유라 상한에 밀리지 않게 앞에 둔다
        is_yoy = str(cur.get("group", "")).startswith(YOY_GROUP)
        period_moves.append(((is_yoy, ratio), {
            "kind": "period", "text": text, "cite": latest["cite"], "inputs": [prv["cite"], cur["cite"]],
            "value": diff, "unit": unit, "publishedDate": latest["publishedDate"],
        }))

    period_moves.sort(key=lambda m: m[0], reverse=True)
    facts = [m for _, m in period_moves[:MAX_PERIOD_FACTS]]

    # 같은 계정 · 기간 · 기간 길이 · 연결/별도 · 단위를 가진 회사 간 차이
    buckets: dict[tuple[Any, ...], dict[str, dict[str, Any]]] = defaultdict(dict)
    for line in lines.values():
        # 비율(%)끼리의 차이는 %p라 단위 표기가 틀리므로 회사 간 차이를 만들지 않는다
        if line.get("source") != "공시" or line.get("value") is None or line.get("unit") == "%":
            continue
        if NOTE_TABLE_CITE_RE.match(str(line.get("cite", ""))):
            continue  # ponytail: 주석 표 전체를 뺀다. 근거 줄에 차원 멤버가 실리면 같은 멤버끼리 비교하게 넓힌다
        account = _account_key(line)
        if account is None or not line.get("company") or not line.get("period"):
            continue
        key = (account, line["period"], line.get("months"), line.get("basis"), line.get("unit"))
        # 같은 회사가 여러 번 나오면 최신 공시 값 사용
        prev_line = buckets[key].get(line["company"])
        if prev_line is None or line["publishedDate"] > prev_line["publishedDate"]:
            buckets[key][line["company"]] = line

    company_diffs: list[tuple[float, dict[str, Any]]] = []
    for (_, _, _, _, unit), by_company in buckets.items():
        if len(by_company) < 2:
            continue
        ordered = sorted(by_company.values(), key=lambda x: x["value"], reverse=True)
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                hi, lo = ordered[i], ordered[j]
                if hi.get("raw") is not None and lo.get("raw") is not None and hi.get("rawUnit") == lo.get("rawUnit"):
                    diff_eok = to_eok(hi["raw"] - lo["raw"], hi["rawUnit"])[0]
                    diff = diff_eok if diff_eok is not None else round(hi["value"] - lo["value"], 1)
                else:
                    diff = round(hi["value"] - lo["value"], 1)
                latest = max((hi, lo), key=lambda x: x["publishedDate"])
                text = (
                    f"{line_period(hi)} {hi['label']} 회사 간 비교: "
                    f"{hi['company']} {fmt(hi['value'])}{unit} vs {lo['company']} {fmt(lo['value'])}{unit} "
                    f"(차이 {fmt(diff)}{unit})"
                )
                company_diffs.append((abs(diff), {
                    "kind": "company", "text": text, "cite": latest["cite"], "inputs": [hi["cite"], lo["cite"]],
                    "value": diff, "unit": unit, "publishedDate": latest["publishedDate"],
                }))

    company_diffs.sort(key=lambda m: m[0], reverse=True)
    facts.extend(m for _, m in company_diffs[:MAX_COMPANY_FACTS])
    return facts
