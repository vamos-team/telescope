"""재무 지표 값(api-spec 4.4). 서버는 지표 값 목록만 돌려주고, 비율·합계·증감·억원 환산은 화면 코드가 한다.

기간: 연간 '2025', 분기 '2025Q1'. 분기 손익은 그 분기 3개월 값이고, 4분기는 '연간 − 3분기 누적'으로
계산해 derived에 두 원본을 함께 준다. 잔액(재무상태표) 값은 그 시점 값을 그대로 읽는다.
같은 기간이 여러 공시에 나오면 그 기간을 자기 기간으로 하는 공시(정정본만 적재돼 있음)를 먼저 쓰고,
없으면 가장 최근 공시의 비교 열을 쓴다.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from errors import InvalidQuery
from stores.companies import Companies, company_name
from stores.duckdb import xbrl
from stores.duckdb.tables import dataset as filing_dataset

SKT, KT = "00159023", "00190321"
_PPE, _INTG = "ifrs-full_PropertyPlantAndEquipment", "ifrs-full_IntangibleAssetsOtherThanGoodwill"
_KT_CAPEX = "entity00190321_AcquisitionOfIntangibleAssetAndInvestmentPropertyOfCashFlowsFromUsedInInvestingActivities"
# 회사를 지정하지 않으면 이 판의 대상 회사 전부(Companies.default_names, #904). 표가 없는 예전 판은 고정 목록 4사


@dataclass(frozen=True)
class Metric:
    id: str
    name: str
    concepts: tuple[str, ...] = ()                  # 앞에서부터 있는 것
    kind: str = "flow"                              # flow(기간 값) · stock(잔액) · member(차원 값) · none(XBRL에 없음)
    quarterly: bool = False                         # 분기 값도 낸다(손익: 매출·영업이익)
    separate_for: tuple[str, ...] = ()              # 별도 기준도 내는 회사(고유번호)
    aliases: tuple[str, ...] = ()                   # 표 검색의 개념 사전 확장에 쓴다
    company_concepts: dict[tuple[str, str], tuple[str, ...]] = field(default_factory=dict)  # (회사, 기준) → 지정 개념


METRICS: tuple[Metric, ...] = (
    Metric("rev", "매출(영업수익)", ("ifrs-full_Revenue", "dart_OperatingRevenue",
           "ifrs-full_RevenueFromContractsWithCustomers"), quarterly=True, separate_for=(SKT,),
           aliases=("매출", "매출액", "영업수익", "수익", "revenue")),
    Metric("op", "영업이익", ("dart_OperatingIncomeLoss",), quarterly=True, separate_for=(SKT,),
           aliases=("영업이익", "영업손익", "operating income")),
    Metric("ni", "당기순이익", ("ifrs-full_ProfitLoss",), aliases=("순이익", "당기순이익", "당기순손익")),
    Metric("fee", "지급수수료", ("dart_Commissions",), aliases=("지급수수료", "수수료")),
    Metric("dep", "감가상각비", ("ifrs-full_DepreciationAndAmortisationExpense", "ifrs-full_DepreciationExpense"),
           aliases=("감가상각비", "감가상각", "상각비")),
    Metric("pay", "종업원급여", ("ifrs-full_EmployeeBenefitsExpense",), aliases=("종업원급여", "인건비", "급여")),
    Metric("finI", "금융수익", ("ifrs-full_FinanceIncome",), aliases=("금융수익",)),
    Metric("finC", "금융비용", ("ifrs-full_FinanceCosts",), aliases=("금융비용", "이자비용")),
    Metric("tax", "법인세비용", ("ifrs-full_IncomeTaxExpenseContinuingOperations",), aliases=("법인세", "법인세비용")),
    Metric("A", "자산총계", ("ifrs-full_Assets",), kind="stock", aliases=("자산", "자산총계", "총자산")),
    Metric("L", "부채총계", ("ifrs-full_Liabilities",), kind="stock", separate_for=(SKT,),
           aliases=("부채", "부채총계", "총부채")),
    Metric("E", "자본총계", ("ifrs-full_Equity",), kind="stock", separate_for=(SKT,), aliases=("자본", "자본총계")),
    Metric("cash", "현금및현금성자산", ("ifrs-full_CashAndCashEquivalents",), kind="stock",
           aliases=("현금", "현금및현금성자산")),
    Metric("curA", "유동자산", ("ifrs-full_CurrentAssets",), kind="stock", aliases=("유동자산",)),
    Metric("curL", "유동부채", ("ifrs-full_CurrentLiabilities",), kind="stock", aliases=("유동부채",)),
    Metric("ppe", "유형자산", (_PPE,), kind="stock", aliases=("유형자산",)),
    Metric("intg", "무형자산", (_INTG,), kind="stock", aliases=("무형자산",)),
    Metric("cfo", "영업활동 현금흐름", ("ifrs-full_CashFlowsFromUsedInOperatingActivities",),
           aliases=("영업활동현금흐름", "영업현금흐름")),
    Metric("cfi", "투자활동 현금흐름", ("ifrs-full_CashFlowsFromUsedInInvestingActivities",),
           aliases=("투자활동현금흐름", "투자현금흐름")),
    Metric("cff", "재무활동 현금흐름", ("ifrs-full_CashFlowsFromUsedInFinancingActivities",),
           aliases=("재무활동현금흐름", "재무현금흐름")),
    Metric("ppeDep", "유형자산 감가상각비", ("ifrs-full_DepreciationPropertyPlantAndEquipment",),
           aliases=("유형자산감가상각비",)),
    # KT 연결은 회사 확장 개념(이름표 '유형자산 및 투자부동산의 취득'). 이름에 IntangibleAsset이 있지만 무형자산 취득이 아니다(api-spec 4.4 주의).
    Metric("capex", "CapEx(유형자산 취득)", ("ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",),
           separate_for=(SKT,), aliases=("capex", "설비투자", "유형자산의취득", "유형자산취득"),
           company_concepts={(KT, "consolidated"): (_KT_CAPEX,)}),
    Metric("asset", "유형·무형자산 계정별 장부금액", (_PPE, _INTG), kind="member"),
    Metric("mob", "이동전화수익", kind="none"),
    Metric("dps", "주당 배당금", kind="none"),
    Metric("payout", "배당성향", kind="none"),
)
BY_ID = {m.id: m for m in METRICS}


def metric_keys() -> list[dict[str, Any]]:
    return [{"id": m.id, "name": m.name, "kind": m.kind, "quarterly": m.quarterly,
             "separateFor": [company_name(c) for c in m.separate_for]} for m in METRICS]


# 자산 계정 지표의 멤버 이름(화면 키). 회사 확장 멤버는 이름에 든 낱말로 맞춘다.
_CLASS_AXES = ("ifrs-full_ClassesOfPropertyPlantAndEquipmentAxis", "ifrs-full_ClassesOfIntangibleAssetsOtherThanGoodwillAxis")
_MEMBER_KEYS = {
    "ifrs-full_LandMember": "land", "ifrs-full_BuildingsMember": "bldg", "dart_StructureMember": "strc",
    "ifrs-full_MachineryMember": "mach", "ifrs-full_ConstructionInProgressMember": "cip",
    "ifrs-full_OtherPropertyPlantAndEquipmentMember": "oppe", "ifrs-full_RightofuseAssetsMember": "rou",
    "dart_RightForFacilityUseMember": "memb", "ifrs-full_OtherIntangibleAssetsMember": "ointg",
    "ifrs-full_CopyrightsPatentsAndOtherIndustrialPropertyRightsServiceAndOperatingRightsMember": "ip",
}
_ENTITY_MEMBER_KEYS = (("FrequencyLicense", "freq"), ("FacilityUseVoucher", "fac"), ("LeasePremium", "lease"))

_PERIOD = re.compile(r"(\d{4})(?:Q([1-4]))?")
_QUARTER_END = {(3, 31): 1, (6, 30): 2, (9, 30): 3, (12, 31): 4}


def period_key(p: str) -> tuple[int, int]:
    """'2025' → (2025, 5), '2025Q1' → (2025, 1). 연간 값은 그해 4분기 뒤에 둔다."""
    m = _PERIOD.fullmatch(p)
    if not m:
        raise InvalidQuery(f"기간 형식이 올바르지 않습니다: {p} (연간 2025, 분기 2025Q1)")
    return int(m.group(1)), int(m.group(2) or 5)


def _bound(p: str, low: bool) -> tuple[int, int]:
    """범위 끝. 연간 '2021'은 그해 전체(1분기 ~ 연간)를 뜻한다."""
    y, q = period_key(p)
    return (y, q) if "Q" in p else (y, 0 if low else 9)


@dataclass
class _Fact:
    rcept_no: str
    corp: str
    report_code: str
    period_end: date
    concept: str
    ptype: str
    start: date | None
    end: date
    value: float
    scope: str
    member: str | None = None


def query_metrics(cur, companies: list[str] | None = None, metrics: list[str] | None = None,
                  period_from: str | None = None, period_to: str | None = None, as_of: date | None = None,
                  same: dict[str, str] | None = None) -> dict[str, Any]:
    # 회사 목록은 이 판의 대상 회사 표(#904)로 읽는다. 표가 없는 예전 판은 고정 목록 4사와 같다
    co = Companies.of(cur)
    names = companies or co.default_names()
    corps = []
    for n in names:
        code = co.code_of(n)
        if code is None:
            raise InvalidQuery(f"알 수 없는 회사입니다: {n}")
        if code not in corps:              # 같은 회사를 이름·고유번호로 두 번 줘도 한 번만
            corps.append(code)
    ids = list(dict.fromkeys(metrics or [m.id for m in METRICS]))
    wanted = [BY_ID.get(m) for m in ids]
    if None in wanted:
        raise InvalidQuery(f"알 수 없는 지표입니다: {[m for m, w in zip(ids, wanted) if w is None]}")
    lo = _bound(period_from, low=True) if period_from else (0, 0)
    hi = _bound(period_to, low=False) if period_to else (9999, 9)
    in_range = lambda p: lo <= period_key(p) <= hi  # noqa: E731

    same = same if same is not None else xbrl.same_matches(cur)
    filings = _filings(cur, corps, as_of)
    candidates = {(m.id, c, b): _candidates(m, c, b, same) for m in wanted for c in corps for b in _bases(m, c)}
    concepts = sorted({x for v in candidates.values() for x in v})
    facts = _facts(cur, corps, concepts, as_of) if concepts else []
    members = _member_facts(cur, corps, as_of) if any(m.kind == "member" for m in wanted) else []
    roles = _statement_roles(cur, [f["rcept_no"] for f in filings], concepts) if concepts else {}

    own = _own_periods(filings)
    universe = {p for ps in own.values() for p in ps}
    values: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for m in wanted:
        for corp in corps:
            for basis in _bases(m, corp):
                got = _values(m, corp, basis, candidates.get((m.id, corp, basis), ()), facts, members, roles,
                              co.display_name(corp))
                got = [v for v in got if in_range(v["period"])]
                values += got
                have = {(v["period"], v.get("member")) for v in got}
                have_periods = {p for p, _ in have}
                for p in sorted((p for p in universe if in_range(p) and _granular(m, p)), key=period_key):
                    if p in have_periods:
                        continue
                    reason = ("not_in_xbrl" if m.kind == "none"
                              else "not_loaded" if not _loaded(p, own.get(corp, set())) else "no_concept")
                    missing.append({"metric": m.id, "company": co.display_name(corp), "basis": basis,
                                    "period": p, "reason": reason})
    latest = max(filings, key=lambda f: f["loaded_at"], default=None)
    return {"values": values, "missing": missing,
            "dataset": filing_dataset(latest) if latest else {"version": None, "loadedAt": None}}


# ---- 내부 ----

def _bases(m: Metric, corp: str) -> list[str]:
    if m.kind == "member":
        return ["separate"] if corp == SKT else []
    return ["consolidated"] + (["separate"] if corp in m.separate_for else [])


def _candidates(m: Metric, corp: str, basis: str, same: dict[str, str]) -> tuple[str, ...]:
    """지정 개념 → 표준 개념(앞에서부터) → 그 표준 개념과 같은 뜻인 회사 확장 개념(concept_match)."""
    if m.kind in ("none", "member"):
        return ()
    fixed = m.company_concepts.get((corp, basis), ())
    own = tuple(c for c, std in same.items() if c.startswith(f"entity{corp}_") and std in m.concepts)
    return tuple(dict.fromkeys(fixed + m.concepts + own))


def _granular(m: Metric, p: str) -> bool:
    quarter = "Q" in p
    if m.kind == "member":
        return quarter
    return m.quarterly or not quarter


def _filings(cur, corps: list[str], as_of: date | None) -> list[dict[str, Any]]:
    keys = ("rcept_no", "corp_code", "report_code", "rcept_date", "period_end", "loader_version", "loaded_at")
    rows = cur.execute(f"""
        SELECT {", ".join(keys)} FROM filing WHERE corp_code IN ({",".join("?" * len(corps))})
        {"AND rcept_date <= ?" if as_of else ""}""", [*corps, *([as_of] if as_of else [])]).fetchall()
    return [dict(zip(keys, r)) for r in rows]


def _own_periods(filings: list[dict[str, Any]]) -> dict[str, set[str]]:
    """회사마다 자기 기간으로 적재된 공시가 있는 기간. 사업보고서는 연간과 4분기 둘 다."""
    out: dict[str, set[str]] = defaultdict(set)
    for f in filings:
        y, rc = f["period_end"].year, f["report_code"]
        if rc == "11011":
            out[f["corp_code"]] |= {str(y), f"{y}Q4"}
        elif rc in ("11013", "11012", "11014"):
            out[f["corp_code"]].add(f"{y}Q{ {'11013': 1, '11012': 2, '11014': 3}[rc] }")
    return out


def _loaded(p: str, own: set[str]) -> bool:
    if p.endswith("Q4"):            # 4분기 손익은 사업보고서와 3분기보고서가 모두 있어야 계산한다
        return p in own and f"{p[:4]}Q3" in own
    return p in own


_BASE_SQL = """
    SELECT f.rcept_no, f.corp_code, f.report_code, f.period_end, n.concept, x.period_type, x.start_date,
           x.end_date, n.value, coalesce(s.member, ?) AS scope {member}
    FROM fact_numeric n
    JOIN filing f USING (rcept_no)
    JOIN context x USING (rcept_no, context_id)
    LEFT JOIN context_dim s ON s.rcept_no = n.rcept_no AND s.context_id = n.context_id AND s.axis = ?
    {join}
    WHERE f.corp_code IN ({corps}) AND n.concept IN ({concepts}) AND n.value IS NOT NULL {as_of}
      AND NOT EXISTS (SELECT 1 FROM context_dim d WHERE d.rcept_no = n.rcept_no AND d.context_id = n.context_id
                      AND d.axis <> ? {allow})
    ORDER BY f.rcept_no, n.seq"""


def _facts(cur, corps, concepts, as_of) -> list[_Fact]:
    sql = _BASE_SQL.format(member="", join="", corps=",".join("?" * len(corps)),
                           concepts=",".join("?" * len(concepts)), as_of="AND f.rcept_date <= ?" if as_of else "",
                           allow="")
    rows = cur.execute(sql, [xbrl.CONSOLIDATED_MEMBER, xbrl.SCOPE_AXIS, *corps, *concepts,
                             *([as_of] if as_of else []), xbrl.SCOPE_AXIS]).fetchall()
    return [_Fact(*r[:8], float(r[8]), r[9]) for r in rows]


def _member_facts(cur, corps, as_of) -> list[_Fact]:
    """자산 계정(유형·무형자산 종류 축)의 장부금액. 연결/별도 축과 종류 축만 붙은 잔액 사실."""
    axes = ",".join(f"'{a}'" for a in _CLASS_AXES)
    sql = _BASE_SQL.format(member=", c.member", corps=",".join("?" * len(corps)), concepts="?, ?",
                           join=f"JOIN context_dim c ON c.rcept_no = n.rcept_no AND c.context_id = n.context_id "
                                f"AND c.axis IN ({axes})",
                           as_of="AND f.rcept_date <= ?" if as_of else "", allow=f"AND d.axis NOT IN ({axes})")
    rows = cur.execute(sql, [xbrl.CONSOLIDATED_MEMBER, xbrl.SCOPE_AXIS, *corps, _PPE, _INTG,
                             *([as_of] if as_of else []), xbrl.SCOPE_AXIS]).fetchall()
    return [_Fact(*r[:8], float(r[8]), r[9], r[10]) for r in rows if r[5] == "instant"]


def _statement_roles(cur, rcept_nos: list[str], concepts: list[str]) -> dict[tuple[str, str, str], str]:
    """(접수번호, 개념, 기준) → 그 개념이 실린 재무제표 표의 tableId(코드가 앞인 것)."""
    if not rcept_nos:
        return {}
    out: dict[tuple[str, str, str], str] = {}
    for rcept_no, uri, child in cur.execute(f"""
            SELECT DISTINCT rcept_no, role_uri, child FROM presentation
            WHERE rcept_no IN ({",".join("?" * len(rcept_nos))}) AND child IN ({",".join("?" * len(concepts))})
            ORDER BY rcept_no, role_uri""", [*rcept_nos, *concepts]).fetchall():
        code = xbrl.role_code(uri)
        if xbrl.is_statement(code):
            key = (rcept_no, child, xbrl.basis_of(code))
            if key not in out or code < out[key].split(":")[1]:
                out[key] = xbrl.table_id(rcept_no, code)
    return out


def _period_of(f: _Fact) -> list[tuple[str, str]]:
    """사실 → [(기간, 종류)]. 종류: value(그대로 쓰는 값) · annual(연간) · ytd_q3(3분기 누적)."""
    q = _QUARTER_END.get((f.end.month, f.end.day))
    if f.ptype == "instant":
        if q is None:
            return []
        return [(f"{f.end.year}Q{q}", "value")] + ([(str(f.end.year), "value")] if q == 4 else [])
    months = (f.end.year - f.start.year) * 12 + f.end.month - f.start.month + 1
    if months == 12 and (f.start.month, f.start.day) == (1, 1) and q == 4:
        return [(str(f.end.year), "value"), (f"{f.end.year}Q4", "annual")]
    if months == 3 and q is not None:
        return [(f"{f.end.year}Q{q}", "value")]
    if months == 9 and q == 3:
        return [(f"{f.end.year}Q3", "ytd_q3")]
    return []


def _pick(found: list[tuple[_Fact, str]], concepts: tuple[str, ...]) -> tuple[_Fact, str] | None:
    """그 기간을 자기 기간으로 하는 공시 → 앞 순서 개념 → 최근 공시. 4분기 계산(_q4)도 같은 순서를 쓴다."""
    if not found:
        return None
    rank = {c: i for i, c in enumerate(concepts)}
    return min(found, key=lambda t: (t[1] != "own", rank.get(t[0].concept, 99), -int(t[0].rcept_no)))


def pick_q4_pair(annual_found: list[tuple[_Fact, str]], ytd_found: list[tuple[_Fact, str]],
                 concepts: tuple[str, ...]) -> tuple[_Fact, _Fact] | None:
    """4분기 = 연간 − 3분기 누적은 같은 개념끼리만 뺀다. 개념 순서대로 둘 다 있는 첫 개념을 쓰고, 없으면 None."""
    for c in concepts:
        annual = _pick([t for t in annual_found if t[0].concept == c], concepts)
        ytd = _pick([t for t in ytd_found if t[0].concept == c], concepts)
        if annual is not None and ytd is not None:
            return annual[0], ytd[0]
    return None


def _values(m, corp, basis, concepts, facts, members, roles, name: str | None = None) -> list[dict[str, Any]]:
    scope = xbrl.SCOPE_MEMBER[basis]
    name = name or company_name(corp)
    base = {"metric": m.id, "company": name, "basis": basis, "unit": "원"}
    if m.kind == "member":
        out = {}
        for f in members:
            if f.corp != corp or f.scope != scope:
                continue
            key = _member_key(f.member)
            for p, _ in _period_of(f):
                if "Q" not in p:
                    continue
                own = "own" if f.period_end == f.end else "other"
                cur = out.get((p, key))
                if cur is None or (own == "own" and cur[1] != "own") or (own == cur[1] and f.rcept_no > cur[0].rcept_no):
                    out[(p, key)] = (f, own)
        return [{**base, "period": p, "value": f.value, "conceptId": f.concept, "tableId": None, "member": key}
                for (p, key), (f, _) in sorted(out.items(), key=lambda kv: (period_key(kv[0][0]), kv[0][1]))]

    by: dict[tuple[str, str], list[tuple[_Fact, str]]] = defaultdict(list)
    for f in facts:
        if f.corp != corp or f.scope != scope or f.concept not in concepts:
            continue
        for p, kind in _period_of(f):
            if m.kind == "stock" and kind != "value":
                continue
            by[(p, kind)].append((f, "own" if f.period_end == f.end else "other"))
    out = []
    for p in sorted({p for p, _ in by}, key=period_key):
        if not _granular(m, p):
            continue
        hit = _pick(by.get((p, "value"), []), concepts)
        if hit is not None:
            f = hit[0]
            out.append({**base, "period": p, "value": f.value, "conceptId": f.concept,
                        "tableId": roles.get((f.rcept_no, f.concept, basis))})
        elif m.kind == "flow" and p.endswith("Q4"):
            derived = _q4(p, by, concepts, basis, roles)
            if derived is not None:
                out.append({**base, **derived})
    return out


def _q4(p, by, concepts, basis, roles) -> dict[str, Any] | None:
    """4분기 손익 = 연간(사업보고서) − 3분기 누적(3분기보고서), 같은 개념끼리. 원본 둘을 derived.inputs로."""
    pair = pick_q4_pair(by.get((p, "annual"), []), by.get((f"{p[:4]}Q3", "ytd_q3"), []), concepts)
    if pair is None:
        return None
    a, y = pair
    inputs = [
        {"role": "annual", "tableId": roles.get((a.rcept_no, a.concept, basis)), "conceptId": a.concept,
         "period": p[:4], "value": a.value},
        {"role": "ytd_q3", "tableId": roles.get((y.rcept_no, y.concept, basis)), "conceptId": y.concept,
         "period": f"{p[:4]}Q1-Q3", "value": y.value},
    ]
    return {"period": p, "value": a.value - y.value, "conceptId": a.concept, "tableId": None,
            "derived": {"op": "subtract", "expr": f"연간 {_mil(a.value)} − 3분기 누적 {_mil(y.value)}",
                        "inputs": inputs}}


def _mil(v: float) -> str:
    return f"{round(v / 1_000_000):,}백만원"


def _member_key(member: str) -> str:
    if member in _MEMBER_KEYS:
        return _MEMBER_KEYS[member]
    for word, key in _ENTITY_MEMBER_KEYS:
        if word in member:
            return key
    return member
