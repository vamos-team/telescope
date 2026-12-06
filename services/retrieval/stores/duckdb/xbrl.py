"""XBRL 적재본을 읽을 때 쓰는 공통 규칙(적재기 services/ingestion-worker/loaders/xbrl.py와 같은 뜻)."""
from __future__ import annotations

import re
from datetime import date

SCOPE_AXIS = "ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis"
CONSOLIDATED_MEMBER = "ifrs-full_ConsolidatedMember"   # 축이 없으면 이 기본값(연결)으로 본다
SEPARATE_MEMBER = "ifrs-full_SeparateMember"
SCOPE_MEMBER = {"consolidated": CONSOLIDATED_MEMBER, "separate": SEPARATE_MEMBER}
BASIS_KO = {"consolidated": "연결", "separate": "별도"}

_ROLE_CODE = re.compile(r"role-([DU]\d{6}[a-z]?)$")
# 재무제표: 재무상태표(D2) · 손익계산서(D3) · 포괄손익계산서(D4) · 현금흐름표(D5), 연결(끝 0) · 별도(끝 5).
# 주석: 표준 주석(D8)과 회사가 만든 주석(U8) 묶음 중 표시 구조가 있는 것(끝 0 · 5).
# 'D822100a' · 'U801300a'처럼 끝에 글자가 붙은 묶음은 정의 구조(하위 표의 축)만 있다. 자본변동표(D6)는 뺀다.
_STATEMENT = re.compile(r"D[2-5]\d{4}[05]")
_NOTE = re.compile(r"[DU]8\d{4}[05]")
# '12. 유형자산', '15-1 차입금_사채', '19-1. 담보', 번호가 여럿인 '18, 19 사채 및 차입금' · '18 및 19. …'
_ONE_NO = r"\d+(?:-\d+)?"
_NOTE_NO = re.compile(rf"^({_ONE_NO}(?:\s*(?:,|·|및|와|과)\s*{_ONE_NO})*)\.?\s+(.*)$")
_NOTE_NO_PART = re.compile(_ONE_NO)
_TABLE_ID = re.compile(r"(\d{14}):([DU]\d{6})")
_STRUCTURAL = ("Table", "Axis", "Domain", "Member", "LineItems")
_LABEL_SUFFIX = re.compile(r"\s*\[\s*(구성요소|member|개요|항목|문장영역)\s*\]\s*$", re.I)
_DEFINITION = re.compile(r"^\[([DU]\d{6}[a-z]?)\]\s*(.*?)\s*(?:\|.*)?$")
_BASIS_SUFFIX = re.compile(r"\s*-\s*(연결|별도)\s*$")


def role_code(role_uri: str) -> str | None:
    m = _ROLE_CODE.search(role_uri)
    return m.group(1) if m else None


def is_statement(code: str | None) -> bool:
    return bool(code and _STATEMENT.fullmatch(code))


def is_note(code: str | None) -> bool:
    return bool(code and _NOTE.fullmatch(code))


def basis_of(code: str) -> str:
    return "separate" if code.endswith("5") else "consolidated"


def parse_table_id(table_id: str) -> tuple[str, str] | None:
    m = _TABLE_ID.fullmatch(table_id)
    return (m.group(1), m.group(2)) if m else None


def table_id(rcept_no: str, code: str) -> str:
    return f"{rcept_no}:{code}"


def is_structural(concept: str) -> bool:
    return concept.endswith(_STRUCTURAL)


def clean_label(text: str | None) -> str:
    return _LABEL_SUFFIX.sub("", text or "").strip()


def title_of(definition: str) -> str:
    """'[D210000] 재무상태표, 유동/비유동법 - 연결 | Statement …' → '재무상태표, 유동/비유동법'."""
    m = _DEFINITION.match(definition or "")
    return _BASIS_SUFFIX.sub("", m.group(2)).strip() if m else (definition or "")


def note_title(definition: str) -> tuple[str | None, str]:
    """'[D822100] 12. 유형자산 | …' → ('12', '유형자산'), '15-1 차입금_사채' → ('15-1', '차입금_사채'),
    '18, 19 사채 및 차입금' → ('18, 19', '사채 및 차입금'). 번호가 없으면(예: '특수관계자거래') (None, 제목)."""
    title = title_of(definition)
    m = _NOTE_NO.match(title)
    return (", ".join(note_numbers(m.group(1))), m.group(2)) if m else (None, title)


def note_numbers(note_no: str | None) -> list[str]:
    """'18, 19' → ['18', '19'], '9-1' → ['9-1']."""
    return _NOTE_NO_PART.findall(note_no or "")


def note_matches(note_no: str | None, ref: str) -> bool:
    """행이 가리키는 번호(ref)가 이 묶음의 번호인지. 원본 번호 하나가 여러 묶음으로 나뉘면('9' → '9-1' · '9-2')
    모두 걸리고, 묶음 하나에 번호가 여럿이면('18, 19') 어느 번호로도 걸린다. '9-1'은 '9'나 '9-2'에 걸리지 않는다."""
    return any(n == ref or n.startswith(f"{ref}-") for n in note_numbers(note_no))


def negated(preferred_label: str | None) -> bool:
    """preferred label이 negatedLabel · negatedTerseLabel 등 부호를 뒤집어 보여 주는 자리인지."""
    return (preferred_label or "").rsplit("/", 1)[-1].startswith("negated")


def std_concept(concept: str, same: dict[str, str]) -> str | None:
    """표준 개념. ifrs-full_* · dart_*는 그대로, 회사 확장 개념은 concept_match(same)의 대응, 없으면 None."""
    if not concept.startswith("entity"):
        return concept
    return same.get(concept)


def same_matches(cur) -> dict[str, str]:
    """회사 개념 → 같은 뜻의 표준 개념(점수 높은 것). concept_match는 판 전체에 하나다."""
    rows = cur.execute("""
        SELECT concept, match_concept FROM concept_match
        WHERE relation = 'same' AND match_concept NOT LIKE 'entity%'
        ORDER BY concept, score DESC NULLS LAST, match_concept""").fetchall()
    out: dict[str, str] = {}
    for concept, match in rows:
        out.setdefault(concept, match)
    return out


def cached_same_matches(opened, *, wait_deadline: float | None = None) -> dict[str, str]:
    """판마다 한 번만 읽는다(OpenVersion.memo)."""
    return opened.memo(
        "same_matches",
        lambda: same_matches(opened.cursor(deadline=wait_deadline)),
        wait_deadline=wait_deadline,
    )


def display_order(edges: list[tuple[str, str, float, bool]]) -> tuple[list[tuple[str, bool]], dict[str, str]]:
    """표시 구조 연결선(parent, child, ord, 기초 라벨 여부) → (위에서부터 깊이 우선으로 처음 나온 (개념, 기초 여부) 순서,
    개념 → 부모). 적재기의 display_order와 같은 방법이라, 같은 원본이면 같은 순서가 나온다(행 번호 안정성).
    다만 현금흐름표의 기초·기말 현금처럼 같은 개념이 기초 라벨(periodStart)과 다른 라벨로 함께 걸리면 두 행으로 둔다."""
    kids: dict[str, list[tuple[float, str, bool]]] = {}
    parent: dict[str, str] = {}
    for p, c, o, start in edges:
        kids.setdefault(p, []).append((o or 0, c, start))
        parent.setdefault(c, p)
    children = {c for v in kids.values() for _, c, _ in v}
    order: list[tuple[str, bool]] = []
    seen: set[tuple[str, bool]] = set()
    expanded: set[str] = set()
    stack = [(r, False) for r in reversed(list(kids)) if r not in children]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        order.append(node)
        c = node[0]
        if c in expanded:                # 같은 개념의 두 번째 행은 아래 항목을 다시 펼치지 않는다
            continue
        expanded.add(c)
        stack += [(d, start) for _, d, start in sorted(kids.get(c, []), key=lambda t: t[0], reverse=True)]
    return order, parent


def unit_ko(numerator: str | None, denominator: str | None) -> str:
    if numerator == "iso4217:KRW" and not denominator:
        return "원"
    if numerator and denominator:
        return f"{unit_ko(numerator, None)}/{denominator.split(':')[-1]}"
    return (numerator or "").split(":")[-1]


def year_offset(end: date, period_end: date) -> int:
    return period_end.year - end.year
