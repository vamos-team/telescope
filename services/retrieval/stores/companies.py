"""DART 고유번호 ↔ 화면에 쓰는 회사 이름. 적재본(DuckDB)에는 회사 이름이 없어 여기서 맞춘다."""
from __future__ import annotations

COMPANIES: dict[str, str] = {
    "00159023": "SKT",
    "00190321": "KT",
    "00231363": "LGU+",
    "00243988": "SK브로드밴드",
}
CORP_CODES: dict[str, str] = {name: code for code, name in COMPANIES.items()}


def company_name(corp_code: str) -> str:
    return COMPANIES.get(corp_code, corp_code)


def corp_code_of(name_or_code: str) -> str | None:
    if name_or_code in COMPANIES:
        return name_or_code
    return CORP_CODES.get(name_or_code)
