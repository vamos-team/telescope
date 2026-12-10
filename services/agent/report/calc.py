"""보고서 계산 블록(ai-contract 2.21 `calc`). LLM은 식과 값의 자리만 고르고, 계산과 표기는 코드가 한다."""

from __future__ import annotations

import math

OPS = ("ratio", "diff", "growth", "sum")
MONEY = "억원"


def _num(value: float) -> str:
    """소수 첫째 자리까지, 0이면 소수점을 떼고 천 단위 쉼표."""
    rounded = round(value, 1)
    return f"{rounded:,.0f}" if rounded == int(rounded) else f"{rounded:,.1f}"


def eok_text(value: float) -> str:
    """억원 값을 정수 억원으로 반올림해 "1조 732억원" 모양으로 쓴다(#845, 화면 표기와 같다). 반올림은 0.5를 올린다."""
    n = math.floor(abs(value) + 0.5)
    sign = "-" if value < 0 and n else ""
    jo, eok = divmod(n, 10000)
    if jo and eok:
        return f"{sign}{jo:,}조 {eok:,}억원"
    if jo:
        return f"{sign}{jo:,}조원"
    return f"{sign}{eok:,}억원"


def compute_calc(op: str, values: list[float], unit: str = MONEY) -> tuple[float, str]:
    """계산 값과 표기. `ratio` a/b×100, `diff` a−b, `growth` (a−b)/|b|×100, `sum` 합. 비율·증가율은 소수 첫째 자리 %다.

    `diff`·`sum`은 값의 단위로 쓴다(억원이면 조·억 표기, %면 %p).

    Raises:
        ValueError: 모르는 식, 값 수가 맞지 않음, 분모가 0
    """
    if op not in OPS:
        raise ValueError(f"모르는 계산입니다: {op}")
    if op == "sum":
        if not values:
            raise ValueError("더할 값이 없습니다.")
        total = round(sum(values), 1)
        return total, eok_text(total) if unit == MONEY else f"{_num(total)}{unit}"
    if len(values) != 2:
        raise ValueError("값은 두 개여야 합니다.")
    a, b = values
    if op == "diff":
        d = round(a - b, 1)
        if unit == MONEY:
            return d, eok_text(d)
        return d, f"{_num(d)}{'%p' if unit == '%' else unit}"
    if b == 0:
        raise ValueError("분모가 0입니다.")
    if op == "ratio":
        r = round(a / b * 100, 1)
        return r, f"{r:.1f}%"
    g = round((a - b) / abs(b) * 100, 1)
    return g, f"{g:+.1f}%"
