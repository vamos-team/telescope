"""테스트용 작은 XBRL 적재본. 표 모양은 적재기(services/ingestion-worker/loaders/xbrl.py)의 테이블 중
retrieval이 읽는 열만 같다. SKT(00159023) 공시 셋과 KT(00190321) 사업보고서 하나.

    SKT 2025 사업보고서   20260318000001 (11011, 2025-12-31)
    SKT 2025 3분기보고서  20251114000001 (11014, 2025-09-30)
    SKT 2026 1분기보고서  20260515000001 (11013, 2026-03-31) — 정정본, 앞 접수번호 20260514000009를 교체
                                                    (현금흐름표 role은 있지만 값이 없다)
    KT  2025 사업보고서   20260320000001 (11011, 2025-12-31) — CapEx는 회사 확장 개념, 현금흐름표에 기초·기말 현금
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import duckdb

SCOPE = "ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis"
ROLE = "http://dart.fss.or.kr/role/ifrs/dart_2024-06-30_role-{}"
DEF = {
    "D210000": "[D210000] 재무상태표, 유동/비유동법 - 연결 | Statement of financial position - Consolidated",
    "D320000": "[D320000] 손익계산서, 성격별 분류 - 연결 | Income statement - Consolidated",
    "D320005": "[D320005] 손익계산서, 성격별 분류 - 별도 | Income statement - Separate",
    "D520000": "[D520000] 현금흐름표, 간접법 - 연결 | Statement of cash flows - Consolidated",
    "D610000": "[D610000] 자본변동표 - 연결 | Statement of changes in equity - Consolidated",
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
        uri = ROLE.format(code)
        self.con.execute("INSERT INTO role VALUES (?, ?, ?)", [self.rcept_no, uri, DEF[code]])
        for i, (parent, child, *pl) in enumerate(edges):     # 세 번째 값은 preferred label(없으면 기본 라벨)
            self.con.execute("INSERT INTO presentation VALUES (?, ?, ?, ?, ?, ?)",
                             [self.rcept_no, uri, parent, child, i + 1, pl[0] if pl else ""])
        return uri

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
    con.close()
    return path
