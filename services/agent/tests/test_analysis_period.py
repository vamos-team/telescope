from datetime import date

import pytest

from analysis.period import query_period

AS_OF = date(2026, 12, 9)


@pytest.mark.parametrize("query,expected", [
    ("SK텔레콤은 2026년 3분기 유선통신 매출이 늘었다", "2026Q3"),
    ("2025년 상반기 시니어 요금제", "2025Q2"),
    ("2Q25 분기 순증은 평소보다 크게 뛰었다", "2025Q2"),
    ("2025년 2분기에 발행한 사채의 만기는 2030년 6월 19일이다", "2025Q2"),
    ("2024년 4분기 공시에서 2022년 12월 발행한 기업어음이 2023년 3월 상환됐다", "2024Q4"),
    ("LG유플러스는 2023년 말 순차입금이 증가했다", "2023"),
    ("SKT의 3분기 영업이익은 전년 같은 분기보다 크게 늘었다", "Q3"),
    ("감가상각 증가분은 하반기부터 반영될 것으로 예상된다", "Q4"),
])
def test_reads_period(query, expected) -> None:
    assert query_period(query, AS_OF) == expected


@pytest.mark.parametrize("query", [
    "SKT 침해 사고로 영업이익 손실이 생긴 것으로 보인다",
    "2026년 1~3Q는 사고 전 수준을 회복했다",
    "2Q25 순증은 1Q25보다 컸다",
    "2024년보다 2025년에 설비투자가 줄었다",
    "2027년 매출 2,000억 원을 목표로 한다",
    "영업이익이 3분기 연속 늘었다",
    "작년 3분기보다 비용이 줄었다",
])
def test_ambiguous_or_missing_period_is_none(query) -> None:
    assert query_period(query, AS_OF) is None


def test_without_as_of_is_none() -> None:
    assert query_period("2025년 3분기 매출", None) is None
