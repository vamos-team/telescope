"""문장 마스킹과 문장 속 숫자 추출. 학습 때 임베딩 캐시를 만든 규칙과 같아야 한다."""

import math
import re
from collections.abc import Iterable

import numpy as np

_NUM_MASK_RE = re.compile(r"\d[\d,\.]*")

# 증감률: +67.3%, -12.4%, △7.4%, ▲15%, ▼8.2%
_PCT_SIGNED_RE = re.compile(r"([+\-▲▼△▽])\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*%")
_PCT_PLAIN_RE = re.compile(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*%")
_NEG_CONTEXT_RE = re.compile(r"(감소|하락|축소|하회|줄어|급감|역성장|빠질|낮아)")

# 금액: 4조 3,591억원, 5,660억원, 1,250백만원, 19조원
_JO_EOK_RE = re.compile(r"([+\-△▲▼]?)\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*조\s*(\d+(?:,\d{3})*(?:\.\d+)?)?\s*억?")
_UNIT_AMT_RE = re.compile(r"([+\-△▲▼]?)\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*(조|억|백만|천만)\s*원?")

_TURN_POS_RE = re.compile(r"(흑자\s*전환|흑전)")
_TURN_NEG_RE = re.compile(r"(적자\s*전환|적전|적자\s*지속)")

_NEG_SIGNS = {"-", "▼", "△", "▽"}


def mask_for_deberta(text: str, stock_name: str = "") -> str:
    """종목명은 '동사', 숫자는 '0'으로 바꾼다."""
    s = text or ""
    if stock_name:
        s = s.replace(stock_name, "동사")
    return _NUM_MASK_RE.sub("0", s)


def _to_float(num_str: str) -> float:
    try:
        return float(num_str.replace(",", ""))
    except ValueError:
        return math.nan


def extract_text_scalars(text: str) -> tuple[float, float, float]:
    """문장 하나에서 (증감률 소수, asinh(억원 금액), 흑자·적자 전환 표시)를 뽑는다. 없으면 NaN."""
    if not text:
        return (math.nan, math.nan, 0.0)

    turn = 0.0
    if _TURN_POS_RE.search(text):
        turn = 1.0
    elif _TURN_NEG_RE.search(text):
        turn = -1.0

    pct = math.nan
    m_sig = _PCT_SIGNED_RE.search(text)
    if m_sig:
        val = _to_float(m_sig.group(2))
        if not math.isnan(val):
            sign = -1.0 if m_sig.group(1) in _NEG_SIGNS else 1.0
            pct = float(np.clip(sign * val / 100.0, -2.0, 5.0))
    else:
        m_pl = _PCT_PLAIN_RE.search(text)
        if m_pl:
            val = _to_float(m_pl.group(1))
            if not math.isnan(val):
                # 부호가 없으면 바로 뒤 8자에서 감소를 뜻하는 말을 찾는다
                tail = text[m_pl.end(): m_pl.end() + 8]
                sign = -1.0 if _NEG_CONTEXT_RE.search(tail) else 1.0
                pct = float(np.clip(sign * val / 100.0, -2.0, 5.0))

    amt_asinh = math.nan
    m_je = _JO_EOK_RE.search(text)
    if m_je:
        jo = _to_float(m_je.group(2))
        eok = _to_float(m_je.group(3)) if m_je.group(3) else 0.0
        if not math.isnan(jo):
            total_eok = jo * 10000.0 + (0.0 if math.isnan(eok) else eok)
            sign = -1.0 if m_je.group(1) in _NEG_SIGNS else 1.0
            amt_asinh = math.asinh(sign * total_eok)
    else:
        m_u = _UNIT_AMT_RE.search(text)
        if m_u:
            val = _to_float(m_u.group(2))
            scale = {"조": 10000.0, "억": 1.0, "천만": 0.1, "백만": 0.01}.get(m_u.group(3), 1.0)
            if not math.isnan(val):
                sign = -1.0 if m_u.group(1) in _NEG_SIGNS else 1.0
                amt_asinh = math.asinh(sign * val * scale)

    return (pct, amt_asinh, turn)


def extract_table_row_scalars(label: str, values: Iterable[str] | None) -> tuple[float, float, float]:
    """IR 표의 한 행에서 같은 세 값을 뽑는다. 첫 번째 증감률 셀과 첫 번째 숫자 셀을 쓴다."""
    pct = math.nan
    amt = math.nan
    turn = 0.0
    cells = [str(v).strip() for v in (values if values is not None else []) if v is not None]
    joined = f"{label or ''} " + " ".join(cells)
    if _TURN_POS_RE.search(joined):
        turn = 1.0
    elif _TURN_NEG_RE.search(joined):
        turn = -1.0

    for c in cells:
        if not c:
            continue
        if "%" in c and math.isnan(pct):
            p, _, _ = extract_text_scalars(c)
            if not math.isnan(p):
                pct = p
        elif math.isnan(amt):
            clean = c.replace(",", "").replace("(", "-").replace(")", "").strip()
            if clean and clean[0] in _NEG_SIGNS:
                clean = "-" + clean[1:].strip()
            try:
                amt = math.asinh(float(clean))
            except ValueError:
                pass
    return (pct, amt, turn)
