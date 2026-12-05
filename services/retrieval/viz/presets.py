"""회사 재무 프리셋 → ChartSpec v1. 자료 검색 둘러보기(#400) 패널 중 3사 XBRL 계정으로 만들 수 있는 것을
같은 kind 이름으로 옮겼다. 숫자·비율·증감·단위 환산은 모두 여기서 코드로 계산한다(LLM에 맡기지 않음).

값은 재무 격자(stores/duckdb/grid.py)에서 읽는다: 공시 표 셀 cite와 접수일이 붙고, 기준 시점 이후 공시는
조회 단계에서 빠진다. 걸러서 비면 빈 차트를 돌려주고 다른 범위로 되돌리지 않는다.
연간 값은 4분기 누적(손익·현금흐름) 또는 연말 잔액이다. 기간은 적재된 공시의 분기만 쓴다(비교 열만 있는 기간은 없음).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable

from stores.companies import CORP_CODES
from stores.duckdb.grid import query_grid
from viz.spec import Basis, ChartSpec, ChartType, Company, Format, Period, PresetKind, ReferenceLine, Series, Unit, Point

PEERS: tuple[Company, ...] = ("SKT", "KT", "LGU+")
SCALE = {"eok": 1e8, "bil": 1e9, "tril": 1e12}
UNIT_LABEL = {"eok": "억원", "bil": "십억원", "tril": "조원"}
WINDOW = {"y": 5, "q": 8}                  # 보여 줄 기간 수
LAG = {"y": 1, "q": 4}                     # 전년 같은 기간과의 거리
_MAX_QUARTERS = 40


@dataclass(frozen=True)
class V:
    value: float | None
    cites: tuple[str, ...] = ()
    date: str | None = None


EMPTY = V(None)


def combine(f: Callable[..., float | None], *xs: list[V]) -> list[V]:
    """칸끼리 계산. 입력 중 하나라도 없으면 없음. 근거는 입력 근거를 모두, 접수일은 가장 늦은 것."""
    out = []
    for vs in zip(*xs):
        vals = [v.value for v in vs]
        value = None if None in vals else f(*vals)
        cites = tuple(dict.fromkeys(c for v in vs for c in v.cites))
        dates = [v.date for v in vs if v.date]
        out.append(V(value, cites, max(dates) if dates else None) if value is not None else EMPTY)
    return out


def ratio(a: list[V], b: list[V]) -> list[V]:
    """a / b × 100. 분모가 0 이하이면 없음."""
    return combine(lambda x, y: x / y * 100 if y > 0 else None, a, b)


def yoy(xs: list[V], lag: int) -> list[V]:
    """전년 같은 기간 대비 증감률(%). 이전 값이 0 이하이면 없음."""
    return [EMPTY] * min(lag, len(xs)) + combine(lambda cur, prev: (cur / prev - 1) * 100 if prev > 0 else None,
                                                  xs[lag:], xs[:-lag] if lag else xs)


def minus(a: list[V], b: list[V]) -> list[V]:
    return combine(lambda x, y: x - y, a, b)


def scale(xs: list[V], unit: Unit) -> list[V]:
    return [V(v.value / SCALE[unit], v.cites, v.date) if v.value is not None else v for v in xs]


# ---- 격자 읽기 ----

def _cell(row: dict) -> V:
    if row["value"] is None:
        return EMPTY
    cites = [row["cite"]] if row["cite"] else [i["cite"] for i in (row.get("derived") or {}).get("inputs", []) if i["cite"]]
    return V(row["value"], tuple(cites), row["rcept_date"])


def _load(cur, company: str, accounts: list[str], basis: str, period: Period, as_of: date | None,
          same: dict[str, str]) -> dict[str, dict[str, V]]:
    """계정 → {기간 라벨: 값}. 연간은 4분기 누적·연말 잔액, 분기는 3개월 값·분기말 잔액."""
    g = query_grid(cur, CORP_CODES[company], accounts, basis, _MAX_QUARTERS, as_of,
                   cumulative=period == "y", same=same)
    out: dict[str, dict[str, V]] = {a: {} for a in accounts}
    for row in g["rows"]:
        q = row["quarter"]
        if period == "y" and not q.endswith("Q4"):
            continue
        out[row["account"]][q[:4] if period == "y" else q] = _cell(row)
    return out


# ---- 프리셋 ----

@dataclass
class _Ctx:
    data: dict[str, dict[str, dict[str, V]]]    # 회사 → 계정 → 기간 → 값
    labels: list[str]
    company: Company
    period: Period
    unit: Unit

    def get(self, account: str, company: str | None = None) -> list[V]:
        m = self.data[company or self.company][account]
        return [m.get(label, EMPTY) for label in self.labels]

    def amount(self, account: str) -> list[V]:
        return scale(self.get(account), self.unit)

    def s(self, name: str, points: list[V], fmt: Format = "amount", mark: str = "bar", axis: str = "left",
          company: str | None = None) -> tuple:
        return name, company or self.company, fmt, mark, axis, points


@dataclass(frozen=True)
class Preset:
    title: str
    chart_type: ChartType
    accounts: tuple[str, ...]
    build: Callable[[_Ctx], tuple[list[tuple], list[ReferenceLine]]]
    peers: bool = False


def _kpis(c: _Ctx):
    rev, op = c.get("revenue"), c.get("op_income")
    return [c.s("매출", c.amount("revenue")), c.s("영업이익", c.amount("op_income")),
            c.s("영업이익률", ratio(op, rev), "percent"), c.s("당기순이익", c.amount("net_income")),
            c.s("부채비율", ratio(c.get("total_liabilities"), c.get("total_equity")), "percent"),
            c.s("CapEx", c.amount("capex"))], []


def _perf_combo(c: _Ctx):
    return [c.s("매출", c.amount("revenue")), c.s("영업이익", c.amount("op_income")),
            c.s("영업이익률", ratio(c.get("op_income"), c.get("revenue")), "percent", "line", "right")], []


def _margin_lines(c: _Ctx):
    rev = c.get("revenue")
    return [c.s("영업이익률", ratio(c.get("op_income"), rev), "percent", "line"),
            c.s("순이익률", ratio(c.get("net_income"), rev), "percent", "line")], []


def _growth_rev_op(c: _Ctx):
    lag = LAG[c.period]
    return [c.s("매출 성장률", yoy(c.get("revenue"), lag), "percent"),
            c.s("영업이익 성장률", yoy(c.get("op_income"), lag), "percent")], [ReferenceLine(value=0, label="0%")]


def _stab_ratios(c: _Ctx):
    return [c.s("부채비율", ratio(c.get("total_liabilities"), c.get("total_equity")), "percent", "line"),
            c.s("유동비율", ratio(c.get("current_assets"), c.get("current_liabilities")), "percent", "line")], \
        [ReferenceLine(value=100, label="100%")]


def _bs_le(c: _Ctx):
    return [c.s("부채총계", c.amount("total_liabilities")), c.s("자본총계", c.amount("total_equity"))], []


def _cf_act(c: _Ctx):
    # FCF = 영업활동 현금흐름 − CapEx(유형자산 취득). 투자활동 전체를 빼지 않는다(#406 결정)
    fcf = scale(minus(c.get("ocf"), c.get("capex")), c.unit)
    return [c.s("영업활동", c.amount("ocf")), c.s("투자활동", c.amount("investing_cf")),
            c.s("재무활동", c.amount("financing_cf")), c.s("FCF", fcf, mark="line")], [ReferenceLine(value=0, label="0")]


def _capex_combo(c: _Ctx):
    return [c.s("CapEx", c.amount("capex")), c.s("감가상각비", c.amount("depreciation")),
            c.s("CapEx/감가상각비", ratio(c.get("capex"), c.get("depreciation")), "percent", "line", "right")], \
        [ReferenceLine(value=100, label="100%", axis="right")]


def _peer_opm(c: _Ctx):
    return [c.s(p, ratio(c.get("op_income", p), c.get("revenue", p)), "percent", "line", company=p)
            for p in PEERS], []


PRESETS: dict[str, Preset] = {
    "kpis": Preset("주요 지표", "kpis", ("revenue", "op_income", "net_income", "total_liabilities",
                                         "total_equity", "capex"), _kpis),
    "perf_combo": Preset("매출·영업이익·영업이익률", "combo", ("revenue", "op_income"), _perf_combo),
    "margin_lines": Preset("영업이익률·순이익률", "lines", ("revenue", "op_income", "net_income"), _margin_lines),
    "growth_rev_op": Preset("매출·영업이익 성장률", "bars", ("revenue", "op_income"), _growth_rev_op),
    "stab_ratios": Preset("부채비율·유동비율", "lines", ("total_liabilities", "total_equity", "current_assets",
                                                     "current_liabilities"), _stab_ratios),
    "bs_le": Preset("부채·자본", "bars", ("total_liabilities", "total_equity"), _bs_le),
    "cf_act": Preset("활동별 현금흐름·FCF", "combo", ("ocf", "investing_cf", "financing_cf", "capex"), _cf_act),
    "capex_combo": Preset("CapEx·감가상각비", "combo", ("capex", "depreciation"), _capex_combo),
    "peer_opm": Preset("3사 영업이익률", "lines", ("revenue", "op_income"), _peer_opm, peers=True),
}
assert set(PRESETS) == set(PresetKind.__args__)  # spec의 kind 목록과 맞춘다


def build_preset(cur, kind: PresetKind, company: Company = "SKT", period: Period = "y",
                 basis: Basis = "consolidated", unit: Unit = "eok", *, as_of: date | None,
                 same: dict[str, str], data_version_id: int) -> ChartSpec:
    p = PRESETS[kind]
    if p.peers:
        basis = "consolidated"             # 동종사 비교는 각 사 자회사 포함
    companies = list(PEERS) if p.peers else [company]
    data = {co: _load(cur, co, list(p.accounts), basis, period, as_of, same) for co in companies}
    # 기간: 앞쪽에 증감 계산용 여유(LAG)를 두고 읽은 뒤 마지막 WINDOW개만 보여 준다
    labels = sorted({label for d in data.values() for m in d.values() for label in m})
    ctx = _Ctx(data, labels, company, period, unit)
    raw, refs = p.build(ctx)
    n = WINDOW[period]
    series = [Series(name=name, company=co, format=fmt, mark=mark, axis=axis, highlight=p.peers and co == company,
                     points=[Point(value=v.value, cites=list(v.cites), published_date=v.date) for v in pts[-n:]])
              for name, co, fmt, mark, axis, pts in raw]
    basis_label = "연결" if basis == "consolidated" else "별도"
    period_label = "연간" if period == "y" else "분기(3개월)"
    who = "3사 · 각 사 자회사 포함" if p.peers else f"{company} {basis_label}"
    return ChartSpec(
        kind=kind, chart_type=p.chart_type, title=p.title if p.peers else f"{company} {p.title}",
        subtitle=f"{who} · {period_label}", companies=companies, basis=basis, period=period, unit=unit,
        unit_label=UNIT_LABEL[unit], as_of_date=as_of.isoformat() if as_of else None,
        data_version_id=data_version_id, labels=labels[-n:], series=series, reference_lines=refs,
        missing_count=sum(pt.value is None for s in series for pt in s.points),
    )
