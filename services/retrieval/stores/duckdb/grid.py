"""agent용 재무 격자(docs/ai/api-spec.md 3.2): 회사 하나의 계정 × 최근 분기 값.
손익·현금흐름은 기본이 누적 값이고, 값을 고르는 순서는 화면 지표(metrics._pick)와 같다.
cite는 그 값이 화면 공시 표의 칸과 같을 때만 준다.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any

from errors import InvalidQuery
from stores.companies import Companies
from stores.duckdb import xbrl
from stores.duckdb.metrics import _KT_CAPEX, KT, _Fact, _facts, _filings, _pick, _statement_roles, pick_q4_pair
from stores.duckdb.tables import build_tables


@dataclass(frozen=True)
class Account:
    key: str
    concepts: tuple[str, ...]
    stock: bool = False
    company_concepts: tuple[tuple[str, str, str], ...] = ()  # (고유번호, 기준, 개념): 그 회사·기준은 이 개념을 먼저 본다


ACCOUNTS: dict[str, Account] = {a.key: a for a in (
    Account("revenue", ("ifrs-full_Revenue",)),
    Account("op_income", ("dart_OperatingIncomeLoss",)),
    Account("pretax_income", ("ifrs-full_ProfitLossBeforeTax",)),
    Account("net_income", ("ifrs-full_ProfitLoss",)),
    Account("cogs", ("ifrs-full_CostOfSales",)),
    Account("sga", ("dart_TotalSellingGeneralAdministrativeExpenses", "ifrs-full_SellingGeneralAndAdministrativeExpense")),
    Account("depreciation", ("ifrs-full_DepreciationExpense", "ifrs-full_DepreciationAndAmortisationExpense",
                             "ifrs-full_AdjustmentsForDepreciationExpense")),
    Account("interest_expense", ("ifrs-full_InterestExpense", "ifrs-full_FinanceCosts")),
    # 유형자산 감가상각비는 세 회사 모두 주석(유형자산 변동표)에만 있어 cite가 없다. 범위는 회사마다 같다
    Account("ppe_depreciation", ("ifrs-full_DepreciationPropertyPlantAndEquipment",)),
    Account("ocf", ("ifrs-full_CashFlowsFromUsedInOperatingActivities",)),
    Account("investing_cf", ("ifrs-full_CashFlowsFromUsedInInvestingActivities",)),
    Account("financing_cf", ("ifrs-full_CashFlowsFromUsedInFinancingActivities",)),
    Account("capex", ("ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                      "ifrs-full_PurchaseOfPropertyPlantAndEquipment"), company_concepts=((KT, "consolidated", _KT_CAPEX),)),
    Account("total_assets", ("ifrs-full_Assets",), stock=True),
    Account("total_liabilities", ("ifrs-full_Liabilities",), stock=True),
    Account("total_equity", ("ifrs-full_Equity",), stock=True),
    Account("current_assets", ("ifrs-full_CurrentAssets",), stock=True),
    Account("current_liabilities", ("ifrs-full_CurrentLiabilities",), stock=True),
    Account("cash", ("ifrs-full_CashAndCashEquivalents",), stock=True),
    Account("ppe", ("ifrs-full_PropertyPlantAndEquipment",), stock=True),
    # 전체 차입금만. 단기·장기 같은 구성 항목 하나를 전체로 내지 않는다(전체가 없는 분기는 null)
    Account("borrowings", ("ifrs-full_Borrowings",), stock=True),
)}
BASES = ("consolidated", "separate")
_QUARTER_END = {(3, 31): 1, (6, 30): 2, (9, 30): 3, (12, 31): 4}
_REPORT_QUARTER = {"11013": 1, "11012": 2, "11014": 3, "11011": 4}


def query_grid(cur, corp_code: str, accounts: list[str] | None = None, basis: str = "consolidated",
               max_quarters: int = 12, as_of: date | None = None, cumulative: bool = True,
               same: dict[str, str] | None = None) -> dict[str, Any]:
    co = Companies.of(cur)  # 이 판의 대상 회사 표(#904). 없으면 고정 목록
    corp = co.code_of(corp_code)
    if corp is None:
        raise InvalidQuery(f"알 수 없는 회사입니다: {corp_code}")
    keys = list(dict.fromkeys(accounts or ACCOUNTS))
    unknown = [k for k in keys if k not in ACCOUNTS]
    if unknown:
        raise InvalidQuery(f"알 수 없는 계정입니다: {unknown}", accounts=list(ACCOUNTS))
    if basis not in BASES:
        raise InvalidQuery(f"basis는 {BASES} 중 하나입니다: {basis}")
    if not 1 <= max_quarters <= 40:
        raise InvalidQuery("max_quarters는 1 ~ 40입니다.")

    same = same if same is not None else xbrl.same_matches(cur)
    filings = _filings(cur, [corp], as_of)
    rcept_dates = {f["rcept_no"]: f["rcept_date"] for f in filings}
    quarters = sorted({(f["period_end"].year, _REPORT_QUARTER[f["report_code"]]) for f in filings
                       if f["report_code"] in _REPORT_QUARTER})[-max_quarters:]

    candidates = {k: _candidates(ACCOUNTS[k], corp, basis, same) for k in keys}
    concepts = sorted({c for cs in candidates.values() for c in cs})
    scope = xbrl.SCOPE_MEMBER[basis]
    by: dict[tuple, list[tuple[_Fact, str]]] = defaultdict(list)
    for f in (_facts(cur, [corp], concepts, as_of) if concepts else []):
        if f.scope != scope:
            continue
        for q, kind in _quarters_of(f):
            by[(f.concept, q, kind)].append((f, "own" if f.period_end == f.end else "other"))
    cites = _Cites(cur, {f["rcept_no"]: f for f in filings}, concepts, basis, same)

    rows: list[dict[str, Any]] = []
    for y, q in quarters:
        for k in keys:
            acc, cs = ACCOUNTS[k], candidates[k]
            row = {"quarter": f"{y}Q{q}", "period_end": _quarter_end(y, q).isoformat(), "account": k,
                   "period_type": "instant" if acc.stock else ("ytd" if cumulative else "quarter")}
            if acc.stock:
                picked = _pick(_found(by, cs, y, q, "instant"), cs)
            elif cumulative or q == 1:
                picked = _pick(_found(by, cs, y, q, "ytd"), cs)
            else:
                picked = _pick(_found(by, cs, y, q, "m3"), cs)
                if picked is None:
                    # 3개월 값을 따로 싣지 않은 분기(현금흐름표 2·3분기, 4분기) = 이번 누적 − 직전 분기 누적
                    cur_ytd, prev_ytd = _found(by, cs, y, q, "ytd"), _found(by, cs, y, q - 1, "ytd")
                    rows.append({**row, **_quarter_diff(q, cur_ytd, prev_ytd, cs, cites, rcept_dates)})
                    continue
            rows.append({**row, **_value(picked[0] if picked else None, cites, rcept_dates)})
    return {"corp_code": corp, "company": co.display_name(corp), "basis": basis, "unit": "원",
            "as_of_date": as_of.isoformat() if as_of else None,
            "quarters": [f"{y}Q{q}" for y, q in quarters], "rows": rows}


def _candidates(acc: Account, corp: str, basis: str, same: dict[str, str]) -> tuple[str, ...]:
    # 화면 지표(metrics.capex)와 같게 KT 확장 개념은 연결에만 쓴다. 별도 현금흐름표는 표준 개념이 있다
    fixed = tuple(c for co, b, c in acc.company_concepts if co == corp and b == basis)
    own = tuple(c for c, std in same.items() if c.startswith(f"entity{corp}_") and std in acc.concepts)
    return tuple(dict.fromkeys(fixed + acc.concepts + own))


def _quarters_of(f: _Fact) -> list[tuple[tuple[int, int], str]]:
    """종류: instant(분기 말) · ytd(연초 ~ 분기 말) · m3(분기 3개월)."""
    q = _QUARTER_END.get((f.end.month, f.end.day))
    if q is None:
        return []
    if f.ptype == "instant":
        return [((f.end.year, q), "instant")]
    out = []
    if (f.start.year, f.start.month, f.start.day) == (f.end.year, 1, 1):
        out.append(((f.end.year, q), "ytd"))
    months = (f.end.year - f.start.year) * 12 + f.end.month - f.start.month + 1
    if months == 3:
        out.append(((f.end.year, q), "m3"))
    return out


def _found(by, cs, y, q, kind) -> list[tuple[_Fact, str]]:
    return [t for c in cs for t in by.get((c, (y, q), kind), [])]


def _quarter_end(y: int, q: int) -> date:
    return date(y, 3 * q, 31 if q in (1, 4) else 30)


def _value(f: _Fact | None, cites: _Cites, rcept_dates: dict[str, date]) -> dict[str, Any]:
    if f is None:
        return {"value": None, "concept": None, "rcept_no": None, "rcept_date": None, "cite": None}
    return {"value": f.value, "concept": f.concept, "rcept_no": f.rcept_no,
            "rcept_date": rcept_dates[f.rcept_no].isoformat(), "cite": cites.of(f)}


def _quarter_diff(q, cur_found, prev_found, cs, cites, rcept_dates) -> dict[str, Any]:
    """q분기 3개월 = q분기 누적 − (q−1)분기 누적(같은 개념끼리). 4분기 누적은 연간이다.
    계산 값이라 cite는 원본 둘에만 있다."""
    pair = pick_q4_pair(cur_found, prev_found, cs)
    if pair is None:
        return _value(None, cites, rcept_dates)
    a, y = pair
    return {"value": a.value - y.value, "concept": a.concept, "rcept_no": a.rcept_no,
            "rcept_date": max(rcept_dates[a.rcept_no], rcept_dates[y.rcept_no]).isoformat(), "cite": None,
            "derived": {"op": "subtract", "inputs": [
                {"role": "annual" if q == 4 else f"ytd_q{q}", **_value(a, cites, rcept_dates)},
                {"role": f"ytd_q{q - 1}", **_value(y, cites, rcept_dates)}]}}


class _Cites:
    """그 공시의 재무제표 표에서 같은 개념·기간·값인 칸."""

    def __init__(self, cur, filings: dict[str, dict[str, Any]], concepts: list[str], basis: str,
                 same: dict[str, str]) -> None:
        self.cur, self.filings, self.basis, self.same = cur, filings, basis, same
        self.roles = _statement_roles(cur, list(filings), concepts) if concepts else {}
        self.tables: dict[str, dict[str, Any] | None] = {}

    def of(self, f: _Fact) -> str | None:
        tid = self.roles.get((f.rcept_no, f.concept, self.basis))
        if tid is None:
            return None
        if tid not in self.tables:
            built = build_tables(self.cur, self.filings[f.rcept_no], codes={tid.split(":")[1]}, same=self.same)
            self.tables[tid] = built[0] if built else None
        table = self.tables[tid]
        if table is None:
            return None
        want = {"type": f.ptype, "start": f.start.isoformat() if f.ptype == "duration" else None,
                "end": f.end.isoformat()}
        for c, period in enumerate(table["colPeriods"]):
            if period != want:
                continue
            for row in table["rows"]:
                v = row["values"][c]
                if row["conceptId"] == f.concept and v is not None and abs(v - f.value) < 0.5:
                    return f"[{tid}#r{row['r']}c{c}]"
        return None
