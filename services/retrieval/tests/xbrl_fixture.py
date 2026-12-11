"""테스트용 작은 XBRL 적재본. 표 모양은 적재기(services/ingestion-worker/loaders/xbrl.py)의 테이블 중
retrieval이 읽는 열만 같다. SKT(00159023) 공시 셋과 KT(00190321) 사업보고서 하나.

    SKT 2025 사업보고서   20260318000001 (11011, 2025-12-31)
    SKT 2025 3분기보고서  20251114000001 (11014, 2025-09-30)
    SKT 2026 1분기보고서  20260515000001 (11013, 2026-03-31) — 정정본, 앞 접수번호 20260514000009를 교체
                                                    (현금흐름표 role은 있지만 값이 없다)
    KT  2025 사업보고서   20260320000001 (11011, 2025-12-31) — CapEx는 회사 확장 개념, 현금흐름표에 기초·기말 현금

주석 표(D822100 유형자산)는 SKT 2025 사업보고서와 2026 1분기보고서(정정본)에 있다. 실제 공시처럼 표시 구조는 'D822100'에,
축의 합계(기본) 멤버와 멤버 순서(정의 구조)는 글자가 붙은 'D822100a' · 'D822100b'에 있다.
    하위 표 1  장부금액: 축 2개(유형자산 종류 × 장부금액 구성)
    하위 표 2  변동내역: 축 1개(유형자산 종류), 기초·기말은 같은 개념(유형자산)의 다른 라벨, 감가상각비는 부호 뒤집기 라벨
회사가 만든 주석(U801300 선급비용)은 SKT 2025 사업보고서에만 있다. role 주소가 회사 고유번호로 시작하고,
글자가 붙은 'U801300a'에는 정의 구조만 있다. 같은 공시에 번호가 겹치는 주석도 둔다:
    U801500 '12. 유형자산 - 담보'(값 있음, 12번 두 번째 표), U801600 '7. 선급비용 - 설명'(값 없는 글 주석),
    U801800 '12-1. 유형자산 - 재평가' · U801700 '12-2 유형자산 - 손상'(12번이 나뉜 묶음, 코드순과 번호순이 다르다), U801900 '18, 19 사채 및 차입금'(번호가 둘인 묶음)
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import duckdb

SCOPE = "ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis"
ROLE = "http://dart.fss.or.kr/role/ifrs/dart_2024-06-30_role-{}"
ENTITY_ROLE = "http://dart.fss.or.kr/role/ifrs/entity00159023_2025-12-31_role-{}"
DEF = {
    "D210000": "[D210000] 재무상태표, 유동/비유동법 - 연결 | Statement of financial position - Consolidated",
    "D320000": "[D320000] 손익계산서, 성격별 분류 - 연결 | Income statement - Consolidated",
    "D320005": "[D320005] 손익계산서, 성격별 분류 - 별도 | Income statement - Separate",
    "D520000": "[D520000] 현금흐름표, 간접법 - 연결 | Statement of cash flows - Consolidated",
    "D610000": "[D610000] 자본변동표 - 연결 | Statement of changes in equity - Consolidated",
    "D822100": "[D822100] 12. 유형자산 | 12. Property, Plant and Equipment",
    "D822100a": "[D822100a] 유형자산의 장부금액에 대한 공시 [표] | Disclosure of carrying amounts",
    "D822100b": "[D822100b] 유형자산에 대한 세부 정보 공시 | Disclosure of detailed information",
    "U801300": "[U801300] 7. 선급비용 | 7. Prepaid expenses",
    "U801300a": "[U801300a] 7. 선급비용 | 7. Prepaid expenses",
    "U801500": "[U801500] 12. 유형자산 - 담보 | 12. Pledged property, plant and equipment",
    "U801600": "[U801600] 7. 선급비용 - 설명 | 7. Prepaid expenses - text",
    "U801700": "[U801700] 12-2 유형자산 - 손상 | 12-2 Impairment",
    "U801800": "[U801800] 12-1. 유형자산 - 재평가 | 12-1. Revaluation",
    "U801900": "[U801900] 18, 19 사채 및 차입금 | 18, 19 Bonds and borrowings",
}
LABELS = {
    "ifrs-full_Revenue": "영업수익",
    "entity00159023_RevenueOfRevenue": "매출액",
    "dart_OperatingIncomeLoss": "영업이익(손실)",
    "ifrs-full_Assets": "자산총계",
    "ifrs-full_IncomeStatementAbstract": "손익계산서 [개요]",
    "ifrs-full_StatementOfFinancialPositionAbstract": "재무상태표 [개요]",
    "ifrs-full_StatementOfCashFlowsAbstract": "현금흐름표 [개요]",
    "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": "유형자산의 취득",
    "entity00190321_AcquisitionOfIntangibleAssetAndInvestmentPropertyOfCashFlowsFromUsedInInvestingActivities":
        "유형자산 및 투자부동산의 취득",
    "ifrs-full_CashAndCashEquivalents": "현금및현금성자산",
}

SCHEMA = """
CREATE TABLE filing (rcept_no VARCHAR, corp_code VARCHAR, report_code VARCHAR, rcept_date DATE, period_end DATE,
  source_zip VARCHAR, source_sha256 VARCHAR, loaded_at TIMESTAMP, loader_version VARCHAR, replaces VARCHAR[]);
CREATE TABLE context (rcept_no VARCHAR, context_id VARCHAR, period_type VARCHAR, start_date DATE, end_date DATE);
CREATE TABLE context_dim (rcept_no VARCHAR, context_id VARCHAR, axis VARCHAR, member VARCHAR);
CREATE TABLE unit (rcept_no VARCHAR, unit_id VARCHAR, numerator VARCHAR, denominator VARCHAR);
CREATE TABLE fact_numeric (rcept_no VARCHAR, seq INTEGER, concept VARCHAR, context_id VARCHAR, unit_id VARCHAR,
  decimals VARCHAR, value_text VARCHAR, value DECIMAL(38,6));
CREATE TABLE fact_annotation (rcept_no VARCHAR, seq INTEGER, scope VARCHAR, period_label VARCHAR, precision VARCHAR,
  concept_label VARCHAR, company_labels VARCHAR[], member_labels VARCHAR[], candidate_names VARCHAR[],
  role_uri VARCHAR, display_order INTEGER, member_order INTEGER[], std_parent VARCHAR);
CREATE TABLE label (rcept_no VARCHAR, concept VARCHAR, lang VARCHAR, role VARCHAR, text VARCHAR);
CREATE TABLE presentation (rcept_no VARCHAR, role_uri VARCHAR, parent VARCHAR, child VARCHAR, ord DOUBLE,
  preferred_label VARCHAR);
CREATE TABLE definition (rcept_no VARCHAR, role_uri VARCHAR, src VARCHAR, dst VARCHAR, arcrole VARCHAR, ord DOUBLE);
CREATE TABLE role (rcept_no VARCHAR, role_uri VARCHAR, definition VARCHAR);
CREATE TABLE concept_match (concept VARCHAR, relation VARCHAR, match_type VARCHAR, match_concept VARCHAR,
  match_label VARCHAR, score DOUBLE, query VARCHAR, model VARCHAR);
"""

LOADER = "xbrl-1.0/ingest-1.3"
LOADED_AT = datetime(2026, 11, 30, 19, 0, 0)


class _Filing:
    def __init__(self, con, rcept_no, corp, report, rcept_date, period_end, replaces=()):
        self.con, self.rcept_no, self.seq, self.ctx = con, rcept_no, 0, {}
        con.execute("INSERT INTO filing VALUES (?, ?, ?, ?, ?, '', '', ?, ?, ?)",
                    [rcept_no, corp, report, rcept_date, period_end, LOADED_AT, LOADER, list(replaces)])
        con.execute("INSERT INTO unit VALUES (?, 'KRW', 'iso4217:KRW', NULL)", [rcept_no])
        for concept, text in LABELS.items():
            con.execute("INSERT INTO label VALUES (?, ?, 'ko', 'label', ?)", [rcept_no, concept, text])

    def role(self, code, edges):
        uri = (ENTITY_ROLE if code.startswith("U") else ROLE).format(code)
        self.con.execute("INSERT INTO role VALUES (?, ?, ?)", [self.rcept_no, uri, DEF[code]])
        for i, (parent, child, *pl) in enumerate(edges):     # 세 번째 값은 preferred label(없으면 기본 라벨)
            self.con.execute("INSERT INTO presentation VALUES (?, ?, ?, ?, ?, ?)",
                             [self.rcept_no, uri, parent, child, i + 1, pl[0] if pl else ""])
        return uri

    def definition(self, code, arcs):
        """정의 구조 연결선 (종류, src, dst, ord). 종류는 dimension-default · dimension-domain · domain-member."""
        uri = self.role(code, [])
        for kind, src, dst, o in arcs:
            self.con.execute("INSERT INTO definition VALUES (?, ?, ?, ?, ?, ?)",
                             [self.rcept_no, uri, src, dst, f"http://xbrl.org/int/dim/arcrole/{kind}", o])

    def labels(self, texts):
        for concept, role, text in texts:
            self.con.execute("INSERT INTO label VALUES (?, ?, 'ko', ?, ?)", [self.rcept_no, concept, role, text])

    def context(self, start, end, scope=None, dims=()):
        key = (start, end, scope, tuple(dims))
        if key not in self.ctx:
            cid = f"c{len(self.ctx)}"
            self.ctx[key] = cid
            self.con.execute("INSERT INTO context VALUES (?, ?, ?, ?, ?)",
                             [self.rcept_no, cid, "duration" if start else "instant", start, end])
            if scope:
                self.con.execute("INSERT INTO context_dim VALUES (?, ?, ?, ?)", [self.rcept_no, cid, SCOPE, scope])
            for axis, member in dims:
                self.con.execute("INSERT INTO context_dim VALUES (?, ?, ?, ?)", [self.rcept_no, cid, axis, member])
        return self.ctx[key]

    def fact(self, concept, value, end, start=None, role=None, scope=None, dims=()):
        self.seq += 1
        cid = self.context(start, end, scope, dims)
        self.con.execute("INSERT INTO fact_numeric VALUES (?, ?, ?, ?, 'KRW', '-6', ?, ?)",
                         [self.rcept_no, self.seq, concept, cid, str(value), value])
        self.con.execute("INSERT INTO fact_annotation VALUES (?, ?, '', '', '', ?, [], [], [], ?, ?, [], NULL)",
                         [self.rcept_no, self.seq, LABELS.get(concept, concept), role, self.seq])


IS_EDGES = [("ifrs-full_IncomeStatementAbstract", "ifrs-full_Revenue"),
            ("ifrs-full_Revenue", "entity00159023_RevenueOfRevenue"),
            ("ifrs-full_IncomeStatementAbstract", "dart_OperatingIncomeLoss")]
BS_EDGES = [("ifrs-full_StatementOfFinancialPositionAbstract", "ifrs-full_CashAndCashEquivalents"),
            ("ifrs-full_StatementOfFinancialPositionAbstract", "ifrs-full_Assets")]

# ---- 주석: 12. 유형자산 ----
PPE = "ifrs-full_PropertyPlantAndEquipment"
CLASS_AX, CARRY_AX = "ifrs-full_ClassesOfPropertyPlantAndEquipmentAxis", \
    "ifrs-full_CarryingAmountAccumulatedDepreciationAmortisationAndImpairmentAndGrossCarryingAmountAxis"
PPE_DOM, LAND, BLDG = "ifrs-full_PropertyPlantAndEquipmentMember", "ifrs-full_LandMember", "ifrs-full_BuildingsMember"
ETC_A, ETC_B = "entity00159023_AEquipmentMember", "entity00159023_BEquipmentMember"   # 정의 구조에 없는 회사 멤버
CARRY_DOM, GROSS, ACC_DEP = "ifrs-full_CarryingAmountMember", "ifrs-full_GrossCarryingAmountMember", \
    "ifrs-full_AccumulatedDepreciationAndAmortisationMember"
ADD, DEP = "ifrs-full_AdditionsOtherThanThroughBusinessCombinationsPropertyPlantAndEquipment", \
    "ifrs-full_DepreciationPropertyPlantAndEquipment"
_LR = "http://www.xbrl.org/2003/role/{}"
NOTE_EDGES = [
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentExplanatory", "ifrs-full_CarryingAmountsTextBlock"),
    ("ifrs-full_CarryingAmountsTextBlock", "entity00159023_CarryingAbstract"),
    ("entity00159023_CarryingAbstract", "entity00159023_CarryingTable"),
    ("entity00159023_CarryingAbstract", "entity00159023_CarryingLineItems"),
    ("entity00159023_CarryingTable", CLASS_AX), (CLASS_AX, PPE_DOM),
    (PPE_DOM, BLDG), (PPE_DOM, LAND), (PPE_DOM, ETC_B), (PPE_DOM, ETC_A),     # 표시 순서는 정의 구조와 다르다
    ("entity00159023_CarryingTable", CARRY_AX), (CARRY_AX, CARRY_DOM), (CARRY_DOM, GROSS), (CARRY_DOM, ACC_DEP),
    ("entity00159023_CarryingLineItems", PPE, _LR.format("totalLabel")),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentExplanatory", "ifrs-full_DetailedInformationTextBlock"),
    ("ifrs-full_DetailedInformationTextBlock", "ifrs-full_DisclosureOfPropertyPlantAndEquipmentAbstract"),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentAbstract", "ifrs-full_DisclosureOfPropertyPlantAndEquipmentTable"),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentAbstract",
     "ifrs-full_DisclosureOfPropertyPlantAndEquipmentLineItems"),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentTable", CLASS_AX),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentLineItems", PPE, _LR.format("periodStartLabel")),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentLineItems", ADD),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentLineItems", DEP,
     "http://www.xbrl.org/2009/role/negatedLabel"),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentLineItems", PPE, _LR.format("periodEndLabel")),
]
NOTE_DEFINITION = {
    "D822100a": [("dimension-domain", CLASS_AX, PPE_DOM, 1), ("dimension-default", CLASS_AX, PPE_DOM, 1),
                 ("domain-member", PPE_DOM, LAND, 10), ("domain-member", PPE_DOM, BLDG, 20),
                 ("dimension-domain", CARRY_AX, CARRY_DOM, 1), ("dimension-default", CARRY_AX, CARRY_DOM, 1),
                 ("domain-member", CARRY_DOM, GROSS, 10), ("domain-member", CARRY_DOM, ACC_DEP, 20)],
    "D822100b": [("dimension-domain", CLASS_AX, PPE_DOM, 1), ("dimension-default", CLASS_AX, PPE_DOM, 1),
                 ("domain-member", PPE_DOM, LAND, 10), ("domain-member", PPE_DOM, BLDG, 20)],
}
NOTE_LABELS = [
    (PPE, "label", "유형자산"), (PPE, "totalLabel", "유형자산 합계"),
    (PPE, "periodStartLabel", "기초 유형자산"), (PPE, "periodEndLabel", "기말 유형자산"),
    (ADD, "label", "취득"), (DEP, "label", "감가상각비"), (DEP, "negatedLabel", "감가상각비"),
    (PPE_DOM, "label", "유형자산 [구성요소]"), (LAND, "label", "토지 [구성요소]"), (BLDG, "label", "건물 [구성요소]"),
    (ETC_A, "label", "가설비"), (ETC_B, "label", "나설비"),
    (GROSS, "label", "총장부금액 [구성요소]"), (ACC_DEP, "label", "감가상각누계액 [구성요소]"),
    ("ifrs-full_CarryingAmountsTextBlock", "label", "유형자산의 장부금액에 대한 공시 [표]"),
    ("ifrs-full_DetailedInformationTextBlock", "label", "유형자산에 대한 세부 정보 공시"),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentExplanatory", "label", "유형자산에 대한 공시"),
    ("entity00159023_CarryingAbstract", "label", "유형자산의 장부금액에 대한 공시 [표]"),
    ("ifrs-full_DisclosureOfPropertyPlantAndEquipmentAbstract", "label", "유형자산에 대한 세부 정보 공시"),
]


def _ppe_note(f, end, prev_end, start, scale=1):
    """유형자산 주석. 당기말·전기말 장부금액과 당기 변동내역."""
    uri = f.role("D822100", NOTE_EDGES)
    for code, arcs in NOTE_DEFINITION.items():
        f.definition(code, arcs)
    f.labels(NOTE_LABELS)
    for e, total in ((end, 1_000), (prev_end, 900)):
        total *= scale
        f.fact(PPE, total, e, role=uri)                                          # 합계(기본) 멤버뿐인 행
        f.fact(PPE, total * 3, e, role=uri, dims=[(CARRY_AX, GROSS)])
        f.fact(PPE, -total * 2, e, role=uri, dims=[(CARRY_AX, ACC_DEP)])
        f.fact(PPE, total // 4, e, role=uri, dims=[(CLASS_AX, LAND)])
        f.fact(PPE, total // 2, e, role=uri, dims=[(CLASS_AX, BLDG)])
        f.fact(PPE, total // 10, e, role=uri, dims=[(CLASS_AX, ETC_B)])
        f.fact(PPE, total // 20, e, role=uri, dims=[(CLASS_AX, ETC_A)])
        f.fact(PPE, total, e, role=uri, dims=[(CLASS_AX, BLDG), (CARRY_AX, GROSS)])     # 축 2개
        f.fact(PPE, -total // 2, e, role=uri, dims=[(CLASS_AX, BLDG), (CARRY_AX, ACC_DEP)])
    f.fact(PPE, 999, end, role=uri, scope="ifrs-full_SeparateMember", dims=[(CLASS_AX, LAND)])   # 별도 값은 빠진다
    f.fact(PPE, 7, end, role=uri, dims=[(CLASS_AX, PPE_DOM)])     # 합계 멤버를 적어 둔 사실은 합계 행과 같다(앞 값이 남는다)
    f.fact(ADD, 300 * scale, end, start, role=uri)
    f.fact(ADD, 100 * scale, end, start, role=uri, dims=[(CLASS_AX, BLDG)])
    f.fact(DEP, 200 * scale, end, start, role=uri)
    f.fact(DEP, 150 * scale, end, start, role=uri, dims=[(CLASS_AX, BLDG)])
    return uri


PREPAID = "ifrs-full_CurrentPrepaidExpenses"
PLEDGED = "ifrs-full_PropertyPlantAndEquipmentPledgedAsSecurityForLiabilities"
PREPAID_EDGES = [("entity00159023_PrepaidExpensesAbstract", "entity00159023_PrepaidExpensesTable"),
                 ("entity00159023_PrepaidExpensesAbstract", "entity00159023_PrepaidExpensesLineItems"),
                 ("entity00159023_PrepaidExpensesLineItems", PREPAID)]


def _prepaid_note(f, end, prev_end):
    """회사가 만든 주석(U8). 축 없이 계정 하나."""
    uri = f.role("U801300", PREPAID_EDGES)
    f.definition("U801300a", [])
    f.labels([(PREPAID, "label", "유동 선급비용")])
    f.fact(PREPAID, 120, end, role=uri)
    f.fact(PREPAID, 110, prev_end, role=uri)
    pledged = f.role("U801500", [("entity00159023_PledgedAbstract", "entity00159023_PledgedLineItems"),
                                 ("entity00159023_PledgedLineItems", PLEDGED)])
    f.labels([(PLEDGED, "label", "담보로 제공된 유형자산")])
    f.fact(PLEDGED, 50, end, role=pledged)
    f.role("U801600", [("entity00159023_PrepaidTextAbstract", "ifrs-full_DisclosureOfPrepaymentsExplanatory")])
    for code, concept, value in (("U801700", "entity00159023_PPEImpairment", 20),
                                 ("U801800", "ifrs-full_RevaluationSurplus", 30), ("U801900", "entity00159023_BondsAndBorrowings", 800)):
        u = f.role(code, [(f"entity00159023_{code}Abstract", f"entity00159023_{code}LineItems"),
                          (f"entity00159023_{code}LineItems", concept)])
        f.fact(concept, value, end, role=u)
    return uri


def _year(y):
    return date(y, 1, 1), date(y, 12, 31)


def build(path: Path) -> Path:
    con = duckdb.connect(str(path))
    con.execute(SCHEMA)
    sep = "ifrs-full_SeparateMember"

    # SKT 2025 사업보고서
    a = _Filing(con, "20260318000001", "00159023", "11011", date(2026, 3, 18), date(2025, 12, 31))
    is_c, is_s, bs = a.role("D320000", IS_EDGES), a.role("D320005", IS_EDGES[:1]), a.role("D210000", BS_EDGES)
    a.role("D610000", [])
    for y, rev, op in ((2025, 17_000, 1_700), (2024, 16_000, 1_600)):
        s, e = _year(y)
        a.fact("ifrs-full_Revenue", rev, e, s, is_c)
        a.fact("entity00159023_RevenueOfRevenue", rev, e, s, is_c)
        a.fact("dart_OperatingIncomeLoss", op, e, s, is_c)
        a.fact("ifrs-full_Revenue", rev - 5_000, e, s, is_s, scope=sep)
    a.fact("ifrs-full_Assets", 30_000, date(2025, 12, 31), role=bs)
    a.fact("ifrs-full_ShorttermBorrowings", 500, date(2025, 12, 31), role=bs)   # 전체 차입금 없이 구성 항목만
    a.fact("ifrs-full_Assets", 29_000, date(2024, 12, 31), role=bs)
    a.fact("ifrs-full_CashAndCashEquivalents", 1_500, date(2025, 12, 31), role=bs)
    _ppe_note(a, date(2025, 12, 31), date(2024, 12, 31), date(2025, 1, 1))
    _prepaid_note(a, date(2025, 12, 31), date(2024, 12, 31))

    # SKT 2025 3분기보고서
    q3 = _Filing(con, "20251114000001", "00159023", "11014", date(2025, 11, 14), date(2025, 9, 30))
    is_c, bs = q3.role("D320000", IS_EDGES), q3.role("D210000", BS_EDGES)
    # 부문별 값(다른 축)만 있는 기간은 표의 열이 되지 않는다
    q3.fact("ifrs-full_Revenue", 999, date(2025, 6, 30), date(2025, 4, 1), is_c,
            dims=[("ifrs-full_SegmentsAxis", "entity00159023_MobileMember")])
    for y, (m3, ytd, op3, opy) in ((2025, (4_300, 12_700, 450, 1_300)), (2024, (4_000, 12_000, 400, 1_200))):
        q3.fact("ifrs-full_Revenue", m3, date(y, 9, 30), date(y, 7, 1), is_c)
        q3.fact("ifrs-full_Revenue", ytd, date(y, 9, 30), date(y, 1, 1), is_c)
        q3.fact("dart_OperatingIncomeLoss", op3, date(y, 9, 30), date(y, 7, 1), is_c)
        q3.fact("dart_OperatingIncomeLoss", opy, date(y, 9, 30), date(y, 1, 1), is_c)
    q3.fact("ifrs-full_Assets", 29_500, date(2025, 9, 30), role=bs)
    # 현금흐름은 누적 값만 싣는다(3개월 값 없음). 상반기 누적은 분기 3개월 값 계산용
    cfo = "ifrs-full_CashFlowsFromUsedInOperatingActivities"
    q3.fact(cfo, 9_000, date(2025, 9, 30), date(2025, 1, 1))
    q3.fact(cfo, 5_500, date(2025, 6, 30), date(2025, 1, 1))
    q3.fact("ifrs-full_Assets", 29_000, date(2024, 12, 31), role=bs)

    # SKT 2026 1분기보고서(정정본)
    q1 = _Filing(con, "20260515000001", "00159023", "11013", date(2026, 5, 15), date(2026, 3, 31),
                 replaces=["20260514000009"])
    is_c, bs = q1.role("D320000", IS_EDGES), q1.role("D210000", BS_EDGES)
    q1.role("D520000", [])     # 현금흐름표 role은 있지만 값이 있는 행이 없다 → 만들어지지 않는 표
    q1.fact("ifrs-full_Revenue", 4_400, date(2026, 3, 31), date(2026, 1, 1), is_c)
    q1.fact("ifrs-full_Revenue", 4_100, date(2025, 3, 31), date(2025, 1, 1), is_c)
    q1.fact("ifrs-full_Assets", 31_000, date(2026, 3, 31), role=bs)
    q1.fact("ifrs-full_Assets", 30_000, date(2025, 12, 31), role=bs)
    _ppe_note(q1, date(2026, 3, 31), date(2025, 12, 31), date(2026, 1, 1), scale=2)

    # KT 2025 사업보고서: CapEx는 회사 확장 개념으로만 있다
    kt = _Filing(con, "20260320000001", "00190321", "11011", date(2026, 3, 20), date(2025, 12, 31))
    kt_capex = "entity00190321_AcquisitionOfIntangibleAssetAndInvestmentPropertyOfCashFlowsFromUsedInInvestingActivities"
    # 현금흐름표: 같은 개념(현금)이 기초·기말 라벨로 두 번 걸린다
    cash, cf_root, label_role = "ifrs-full_CashAndCashEquivalents", "ifrs-full_StatementOfCashFlowsAbstract", \
        "http://www.xbrl.org/2003/role/{}"
    cf = kt.role("D520000", [(cf_root, kt_capex), (cf_root, cash, label_role.format("periodStartLabel")),
                             (cf_root, cash, label_role.format("periodEndLabel"))])
    for role, text in (("periodStartLabel", "기초 현금및현금성자산"), ("periodEndLabel", "기말 현금및현금성자산")):
        con.execute("INSERT INTO label VALUES (?, ?, 'ko', ?, ?)", [kt.rcept_no, cash, role, text])
    is_c = kt.role("D320000", IS_EDGES[:1])
    s, e = _year(2025)
    kt.fact(kt_capex, 3_596, e, s, cf)
    kt.fact(cash, 800, date(2024, 12, 31), role=cf)
    kt.fact(cash, 900, e, role=cf)
    kt.fact("ifrs-full_Revenue", 26_000, e, s, is_c)

    con.execute("INSERT INTO concept_match VALUES ('entity00159023_RevenueOfRevenue', 'same', 'concept_id', "
                "'ifrs-full_Revenue', '영업수익', 1, NULL, NULL)")
    _news(con)
    _market(con)
    con.close()
    return path


# 뉴스 적재(ingestion-worker loaders/news.py)와 같은 스키마. 적재기 DDL을 바꾸면 여기도 맞춘다.
NEWS_SCHEMA = """
CREATE SCHEMA news;
CREATE TABLE news.article (
    article_id VARCHAR PRIMARY KEY, url VARCHAR, publisher VARCHAR NOT NULL, publisher_group VARCHAR NOT NULL,
    published_at TIMESTAMP NOT NULL, published_date DATE NOT NULL, modified_at TIMESTAMP,
    title VARCHAR NOT NULL, description VARCHAR, body_text VARCHAR, image_url VARCHAR, author VARCHAR,
    naver_link VARCHAR, google_link VARCHAR, page_file VARCHAR, page_status VARCHAR NOT NULL,
    page_title VARCHAR, page_description VARCHAR, site_name VARCHAR, canonical_url VARCHAR, final_url VARCHAR,
    content_type VARCHAR, page_sha256 VARCHAR
);
CREATE TABLE news.article_alias (alias_id VARCHAR PRIMARY KEY, article_id VARCHAR NOT NULL);
CREATE TABLE news.article_corp (
    article_id VARCHAR NOT NULL, corp_code VARCHAR NOT NULL, queries VARCHAR NOT NULL, PRIMARY KEY (article_id, corp_code)
);
CREATE TABLE news.article_source (
    article_id VARCHAR NOT NULL, source VARCHAR NOT NULL, corp_code VARCHAR, query VARCHAR,
    raw_file VARCHAR NOT NULL, raw_index INTEGER NOT NULL, title_raw VARCHAR, description_raw VARCHAR,
    link_raw VARCHAR, pub_raw VARCHAR, source_name VARCHAR, source_url VARCHAR, collected_at TIMESTAMP
);
"""
NEWS = (  # article_id, corp_code, 발행일, 제목, 요약
    ("a1", "00159023", date(2025, 5, 2), "SKT 해킹 사고 유심 교체", "개인정보 유출"),
    ("a2", "00159023", date(2025, 11, 20), "SKT 해킹 여파 3분기 영업이익 감소", None),
    ("a3", "00190321", date(2025, 5, 3), "KT 해킹 점검", None),
    ("a4", "00159023", date(2025, 6, 1), "100% 할인_이벤트", None),
)
# 화면 조회(#611)용: 원문 주소가 없어 구글 링크만 있고, 두 회사에 걸리고, 본문에만 낱말이 있다. 옛 ID(별칭)가 있다
SHARED = "1111111111111111"
SHARED_ALIAS = "2222222222222222"


def _news(con) -> None:
    con.execute(NEWS_SCHEMA)
    for aid, corp, day, title, desc in NEWS:
        con.execute("INSERT INTO news.article (article_id, url, publisher, publisher_group, published_at, published_date, "
                    "title, description, page_status) VALUES (?, ?, '언론사', 'daily', ?, ?, ?, ?, 'saved')",
                    [aid, f"https://news.example/{aid}", f"{day} 09:00:00", day, title, desc])
        con.execute("INSERT INTO news.article_corp VALUES (?, ?, '[\"회사\"]')", [aid, corp])
    con.execute("INSERT INTO news.article (article_id, url, publisher, publisher_group, published_at, published_date, "
                "modified_at, title, description, body_text, image_url, author, naver_link, google_link, page_status) "
                "VALUES (?, NULL, '방송사', 'broadcast', '2025-06-30 16:00:00', '2025-07-01', NULL, '통신 요금 인하', "
                "'요금 경쟁', '두 회사가 임원 인사를 냈다', 'https://img.example/1.jpg', '기자', "
                "'https://n.news.example/1', 'https://news.google.example/1', 'none')", [SHARED])
    con.execute("INSERT INTO news.article_corp VALUES (?, '00159023', '[\"SKT\"]'), (?, '00190321', '[\"KT\", \"요금\"]')",
                [SHARED, SHARED])
    con.execute("INSERT INTO news.article_alias VALUES (?, ?)", [SHARED_ALIAS, SHARED])
    con.execute("INSERT INTO news.article_source (article_id, source, corp_code, query, raw_file, raw_index, title_raw, "
                "pub_raw, collected_at) VALUES (?, 'naver', '00159023', 'SKT', 'raw/news/1.json', 0, '통신 요금 인하', "
                "'Tue, 01 Jul 2025 01:00:00 +0900', '2025-07-01 00:00:00')", [SHARED])


# 시세 적재(ingestion-worker loaders/market.py)와 같은 스키마. 적재기 DDL을 바꾸면 여기도 맞춘다.
MARKET_SCHEMA = """
CREATE SCHEMA market;
CREATE TABLE market.company (
    corp_code VARCHAR PRIMARY KEY, corp_name VARCHAR, corp_name_eng VARCHAR, stock_name VARCHAR, stock_code VARCHAR,
    induty_code VARCHAR
);
CREATE TABLE market.price_daily (
    symbol VARCHAR NOT NULL, trade_date DATE NOT NULL, close DOUBLE, PRIMARY KEY (symbol, trade_date)
);
"""
SKT_SYMBOL = "017670"
# (종목, 거래일, 종가). 비었거나 0 이하인 종가는 읽을 때 빠진다
PRICES = (
    (SKT_SYMBOL, date(2025, 9, 25), 50000.0), (SKT_SYMBOL, date(2025, 9, 26), 0.0),
    (SKT_SYMBOL, date(2025, 9, 29), None), (SKT_SYMBOL, date(2025, 9, 30), 51000.0),
    (SKT_SYMBOL, date(2025, 10, 1), 52000.0),
    ("KOSPI", date(2025, 9, 29), 3400.5), ("KOSPI", date(2025, 9, 30), 3450.25), ("KOSPI", date(2025, 10, 1), 3500.0),
)


def _market(con) -> None:
    con.execute(MARKET_SCHEMA)
    con.execute("INSERT INTO market.company VALUES ('00159023', 'SK텔레콤', NULL, 'SK텔레콤', ?, '61220')", [SKT_SYMBOL])
    con.execute("INSERT INTO market.company VALUES ('00190321', '케이티', NULL, 'KT', NULL, NULL)")  # 종목 코드 없음
    for symbol, day, close in PRICES:
        con.execute("INSERT INTO market.price_daily VALUES (?, ?, ?)", [symbol, day, close])
