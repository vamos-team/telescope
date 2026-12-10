"""검색어에 적힌 기간을 `search_documents`의 `period` 값으로 읽는다.

`2025Q3`(연도와 분기), `2025`(연도만), `Q3`(분기만) 중 하나다. 기간이 없거나 둘 이상이라 하나로 정할 수 없으면 None이고,
그때는 기간으로 좁히지 않는다. 어느 문서의 분기인지 푸는 것은 retrieval이 한다.
"""

from __future__ import annotations

import re
from datetime import date

_PAIRS = (
    (re.compile(r"(20\d\d)\s*년도?\s*([1-4])\s*(?:분기|Q)"), 1, 2),
    (re.compile(r"(20\d\d)\s*Q([1-4])"), 1, 2),
    (re.compile(r"(?<![\d~])([1-4])Q\s*'?(\d\d)(?!\d)"), 2, 1),
)
_HALF_PAIR = re.compile(r"(20\d\d)\s*년도?\s*(상|하)반기")
_YEAR = re.compile(r"(20\d\d)\s*년")
_QUARTER = re.compile(r"(?<![\d~.])([1-4])\s*(?:분기|Q(?!\d))(?!\s*(?:연속|만에|동안|간))")
_RANGE = re.compile(r"[1-4]\s*(?:분기|Q)?\s*[~∼]\s*[1-4]\s*(?:분기|Q)")
_RELATIVE = re.compile(r"작년|지난해|전년\s*[1-4]")
_HALF = {"상": "2", "하": "4"}


def query_period(query: str, as_of: date | None) -> str | None:
    if as_of is None or _RANGE.search(query):
        return None
    pairs = set()
    for pattern, year, quarter in _PAIRS:
        for m in pattern.finditer(query):
            y = m[year] if len(m[year]) == 4 else f"20{m[year]}"
            pairs.add((y, m[quarter]))
    pairs |= {(m[1], _HALF[m[2]]) for m in _HALF_PAIR.finditer(query)}
    pairs = {(y, q) for y, q in pairs if int(y) <= as_of.year}
    if pairs:
        return "{}Q{}".format(*pairs.pop()) if len(pairs) == 1 else None

    mentioned = set(_YEAR.findall(query))
    years = {y for y in mentioned if int(y) <= as_of.year}
    quarters = set(_QUARTER.findall(query)) | {q for word, q in _HALF.items() if f"{word}반기" in query}
    if len(years) > 1 or len(quarters) > 1:
        return None
    if years:
        return f"{years.pop()}Q{quarters.pop()}" if quarters else years.pop()
    if quarters and not mentioned and not _RELATIVE.search(query):
        return f"Q{quarters.pop()}"
    return None
