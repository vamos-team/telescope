"""DART 고유번호 ↔ 화면에 쓰는 회사 이름.

판(DuckDB)에 대상 회사 표 `market.target_company`(#904, 적재기가 시세 단계에서 남김)가 있으면 그 판의 회사 목록으로
읽는다({@link Companies}). 표가 없는 예전 판이나 커서가 없는 곳은 아래 고정 목록을 쓴다. 지금 4곳은 표가 있어도 예전
표기를 그대로 쓴다(재무·표 응답의 SK브로드밴드, 뉴스 화면의 SKB). 표에만 있는 새 회사는 표의 짧은 이름을 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass

# 재무·표 응답의 회사 이름(예전 고정 목록). 지금 4곳은 판의 표가 있어도 이 표기를 쓴다
COMPANIES: dict[str, str] = {
    "00159023": "SKT",
    "00190321": "KT",
    "00231363": "LGU+",
    "00243988": "SK브로드밴드",
}
CORP_CODES: dict[str, str] = {name: code for code, name in COMPANIES.items()}
# 뉴스 화면의 회사 이름(frontend api-spec 5.1 company). 재무 응답과 달리 SKB다
SCREEN_COMPANIES: dict[str, str] = {"00159023": "SKT", "00190321": "KT", "00231363": "LGU+", "00243988": "SKB"}
# 표가 없는 예전 판의 차트 회사·동종사(상장 3사). 표가 있으면 표의 상장사(종목코드 있는 회사)를 쓴다(#912)
LISTED_CODES: tuple[str, ...] = ("00159023", "00190321", "00231363")
TARGET_TABLE = "market.target_company"


def company_name(corp_code: str) -> str:
    """고정 목록의 회사 이름. 판을 모르는 곳(커서 없음)에서 쓴다. 판을 알면 `Companies.of(cur).display_name`."""
    return COMPANIES.get(corp_code, corp_code)


def corp_code_of(name_or_code: str) -> str | None:
    """고정 목록으로 이름·고유번호를 고유번호로 바꾼다. 판을 알면 `Companies.of(cur).code_of`."""
    if name_or_code in COMPANIES:
        return name_or_code
    return CORP_CODES.get(name_or_code)


@dataclass(frozen=True)
class Target:
    """판의 대상 회사 한 곳(`market.target_company`)."""

    corp_code: str
    short_name: str
    name: str
    stock_code: str | None


class Companies:
    """한 판의 회사 목록. 판에 대상 회사 표가 있으면 그 목록과 고정 목록을 합치고, 없으면 고정 목록만 쓴다."""

    def __init__(self, targets: list[Target] | None = None) -> None:
        self.targets = list(targets or [])
        self._by_code = {t.corp_code: t for t in self.targets}

    @classmethod
    def of(cls, cur) -> "Companies":
        """판의 대상 회사 표를 읽는다. 표가 없는 예전 판이면 고정 목록만 쓴다.

        표가 있는지 먼저 본다. 없는 표를 바로 읽어 실패하게 두면 같은 커서의 다음 조회에 영향을 줄 수 있다."""
        row = cur.execute("SELECT count(*) FROM information_schema.tables "
                          "WHERE table_schema = 'market' AND table_name = 'target_company'").fetchone()
        if not row or not row[0]:
            return cls()
        rows = cur.execute(f"SELECT corp_code, short_name, name, stock_code FROM {TARGET_TABLE} ORDER BY position"
                           ).fetchall()
        return cls([Target(*r) for r in rows])

    def display_name(self, corp_code: str) -> str:
        """재무·표 응답의 회사 이름. 지금 4곳은 예전 표기, 표에만 있는 회사는 짧은 이름, 모르면 고유번호."""
        if corp_code in COMPANIES:
            return COMPANIES[corp_code]
        t = self._by_code.get(corp_code)
        return t.short_name if t else corp_code

    def screen_name(self, corp_code: str) -> str:
        """뉴스 화면의 회사 이름. 지금 4곳은 예전 표기(SKB), 표에만 있는 회사는 짧은 이름, 모르면 고유번호."""
        if corp_code in SCREEN_COMPANIES:
            return SCREEN_COMPANIES[corp_code]
        t = self._by_code.get(corp_code)
        return t.short_name if t else corp_code

    def target(self, corp_code: str) -> Target | None:
        """표의 회사 한 곳. 표에 없으면 None."""
        return self._by_code.get(corp_code)

    def code_of(self, name_or_code: str) -> str | None:
        """이름(재무 표기·짧은 이름·정식 이름)이나 고유번호를 고유번호로 바꾼다. 모르면 None."""
        code = corp_code_of(name_or_code)
        if code is not None:
            return code
        if name_or_code in self._by_code:
            return name_or_code
        for t in self.targets:
            if name_or_code in (t.short_name, t.name):
                return t.corp_code
        return None

    def screen_code_of(self, name: str) -> str | None:
        """뉴스 화면의 회사 이름을 고유번호로 바꾼다(예전 표기 SKB 포함). 모르면 None."""
        for code, screen in SCREEN_COMPANIES.items():
            if screen == name:
                return code
        return self.code_of(name)

    def screen_names(self) -> list[str]:
        """뉴스 화면 요청이 받는 회사 이름(#912). 고정 4곳(SKB 표기)에 표에만 있는 회사의 짧은 이름을 더한다.

        고정 4곳은 표에서 빠져도 받는다(예전 기사를 그 회사로 찾을 수 있게, 이름 대응과 같다)."""
        names = list(SCREEN_COMPANIES.values())
        for t in self.targets:
            if t.corp_code not in SCREEN_COMPANIES:
                names.append(t.short_name)
        return names

    def listed_names(self) -> list[str]:
        """차트 회사·동종사(#912). 표가 있으면 그 판의 상장사(종목코드 있음)의 **짧은 이름**을 표 순서로, 없으면 고정 3사.

        research 차트 입구(#922)가 회사 표의 짧은 이름으로 확인하므로 같은 이름을 쓴다(PR #924 리뷰). 재무 응답의 예전
        표기(SK브로드밴드)를 쓰면 SKB에 종목코드가 생겼을 때 research는 받고 여기서는 거절한다. 지금 3사는 두 이름이 같다."""
        if not self.targets:
            return [COMPANIES[c] for c in LISTED_CODES]
        return [t.short_name for t in self.targets if t.stock_code]

    def default_names(self) -> list[str]:
        """회사를 고르지 않았을 때의 회사(재무 표기). 표가 있으면 그 판의 목록 순서, 없으면 고정 목록."""
        if not self.targets:
            return list(COMPANIES.values())
        return [self.display_name(t.corp_code) for t in self.targets]

    def extra_words(self, screen: bool = False) -> dict[str, str]:
        """표에만 있는 회사의 짧은 이름·정식 이름(소문자) → 회사 이름. 검색어에서 새 회사를 찾을 때 고정 낱말에 더한다."""
        out: dict[str, str] = {}
        for t in self.targets:
            if t.corp_code in COMPANIES:
                continue
            label = self.screen_name(t.corp_code) if screen else self.display_name(t.corp_code)
            for word in (t.short_name, t.name):
                if word:
                    out[word.lower()] = label
        return out
