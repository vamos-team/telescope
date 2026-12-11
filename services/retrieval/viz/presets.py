"""회사 재무 프리셋 → ChartSpec v1. 자료 검색 둘러보기(#400) 패널 중 3사 XBRL 계정으로 만들 수 있는 것을
같은 kind 이름으로 옮겼다. 숫자·비율·증감·단위 환산은 모두 여기서 코드로 계산한다(LLM에 맡기지 않음).

값은 재무 격자(stores/duckdb/grid.py)에서 읽는다: 공시 표 셀 cite와 접수일이 붙고, 기준 시점 이후 공시는
조회 단계에서 빠진다. 걸러서 비면 빈 차트를 돌려주고 다른 범위로 되돌리지 않는다.
연간 값은 4분기 누적(손익·현금흐름) 또는 연말 잔액이다. 기간은 적재된 공시의 분기만 쓴다(비교 열만 있는 기간은 없음).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import time
from typing import Callable

from errors import InvalidQuery
from stores.companies import Companies
from stores.duckdb import xbrl
from stores.duckdb.grid import query_grid
from stores.duckdb.version import OpenVersion
from viz.spec import Basis, ChartSpec, ChartType, Company, Format, Period, Point, PresetKind, ReferenceLine, Series, Unit

SCALE = {"eok": 1e8, "bil": 1e9, "tril": 1e12}
UNIT_LABEL = {"eok": "억원", "bil": "십억원", "tril": "조원"}
WINDOW = {"y": 5, "q": 8}                  # 보여 줄 기간 수
_MAX_QUARTERS = 40
CHART_CACHE_PREFIX = "chart:"
CHART_CACHE_MAX = 512                     # 기준 시점 없는 전체 조합(348건) + 기준 시점 조회 여유분


@dataclass(frozen=True)
class V:
    value: float | None
    cites: tuple[str, ...] = ()
    date: str | None = None
    complete: bool = True                  # 값을 만든 입력마다 cite가 있다


EMPTY = V(None)


def combine(f: Callable[..., float | None], *xs: list[V]) -> list[V]:
    """칸끼리 계산. 입력 중 하나라도 없으면 없음. 근거는 입력 근거를 모두, 접수일은 가장 늦은 것."""
    out = []
    for vs in zip(*xs):
        vals = [v.value for v in vs]
        value = None if None in vals else f(*vals)
        if value is None:
            out.append(EMPTY)
            continue
        cites = tuple(dict.fromkeys(c for v in vs for c in v.cites))
        dates = [v.date for v in vs if v.date]
        out.append(V(value, cites, max(dates) if dates else None, all(v.complete for v in vs)))
    return out


def ratio(a: list[V], b: list[V]) -> list[V]:
    """a / b × 100. 분모가 0 이하이면 없음."""
    return combine(lambda x, y: x / y * 100 if y > 0 else None, a, b)


def growth(cur: list[V], prev: list[V]) -> list[V]:
    """증감률(%). prev는 같은 자리의 전년 같은 기간 값. 전년 값이 0 이하이면 없음."""
    return combine(lambda c, p: (c / p - 1) * 100 if p > 0 else None, cur, prev)


def minus(a: list[V], b: list[V]) -> list[V]:
    return combine(lambda x, y: x - y, a, b)


def scale(xs: list[V], unit: Unit) -> list[V]:
    return [V(v.value / SCALE[unit], v.cites, v.date, v.complete) if v.value is not None else v for v in xs]


def year_ago(label: str) -> str:
    """'2025' → '2024', '2025Q3' → '2024Q3'. 목록 위치가 아니라 기간으로 찾는다(빠진 공시가 있어도 맞게)."""
    return f"{int(label[:4]) - 1}{label[4:]}"


# ---- 격자 읽기 ----

def _cell(row: dict) -> V:
    if row["value"] is None:
        return EMPTY
    if row["cite"]:
        return V(row["value"], (row["cite"],), row["rcept_date"])
    inputs = (row.get("derived") or {}).get("inputs", [])   # 4분기 3개월 = 연간 − 3분기 누적
    cites = tuple(i["cite"] for i in inputs if i["cite"])
    return V(row["value"], cites, row["rcept_date"], complete=bool(inputs) and len(cites) == len(inputs))


def _load(cur, corp_code: str, accounts: list[str], basis: str, period: Period, as_of: date | None,
          same: dict[str, str]) -> dict[str, dict[str, V]]:
    """계정 → {기간 라벨: 값}. 연간은 4분기 누적·연말 잔액, 분기는 3개월 값·분기말 잔액."""
    g = query_grid(cur, corp_code, accounts, basis, _MAX_QUARTERS, as_of,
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
    company: Company | None
    unit: Unit
    peers: tuple[str, ...] = ()               # 동종사 프리셋의 회사(판의 상장사 순서)

    def get(self, account: str, company: str | None = None, shift: Callable[[str], str] = lambda x: x) -> list[V]:
        m = self.data[company or self.company][account]
        return [m.get(shift(label), EMPTY) for label in self.labels]

    def amount(self, account: str) -> list[V]:
        return scale(self.get(account), self.unit)

    def yoy(self, account: str) -> list[V]:
        return growth(self.get(account), self.get(account, shift=year_ago))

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
    return [c.s("매출 성장률", c.yoy("revenue"), "percent"),
            c.s("영업이익 성장률", c.yoy("op_income"), "percent")], [ReferenceLine(value=0, label="0%")]


def _stab_ratios(c: _Ctx):
    return [c.s("부채비율", ratio(c.get("total_liabilities"), c.get("total_equity")), "percent", "line"),
            c.s("유동비율", ratio(c.get("current_assets"), c.get("current_liabilities")), "percent", "line")], \
        [ReferenceLine(value=100, label="100%")]


def _bs_le(c: _Ctx):
    return [c.s("부채총계", c.amount("total_liabilities")), c.s("자본총계", c.amount("total_equity"))], []


def _cf_act(c: _Ctx):
    # FCF = 영업활동 현금흐름 − CapEx(유형자산 취득). 투자활동 전체를 빼지 않는다(#406 결정).
    # KT 연결은 현금흐름표에 유형자산만의 취득 줄이 없어 '유형자산 및 투자부동산의 취득'을 쓴다(visualization.md 4장)
    fcf = scale(minus(c.get("ocf"), c.get("capex")), c.unit)
    return [c.s("영업활동", c.amount("ocf")), c.s("투자활동", c.amount("investing_cf")),
            c.s("재무활동", c.amount("financing_cf")), c.s("FCF", fcf, mark="line")], [ReferenceLine(value=0, label="0")]


def _capex_combo(c: _Ctx):
    # 둘러보기 패널과 같은 유형자산 감가상각비(무형자산 상각 제외). 주석에만 있어 cite가 없다.
    # 주석 변동표는 해에 따라 음수로 적기도 한다(SKT 2022·2023). 비용 크기라 절댓값을 쓴다
    dep = [V(abs(v.value), v.cites, v.date, v.complete) if v.value is not None else v for v in c.get("ppe_depreciation")]
    return [c.s("CapEx", c.amount("capex")), c.s("유형자산 감가상각비", scale(dep, c.unit)),
            c.s("CapEx/유형자산 감가상각비", ratio(c.get("capex"), dep), "percent", "line", "right")], \
        [ReferenceLine(value=100, label="100%", axis="right")]


def _peer_opm(c: _Ctx):
    # 둘러보기 '영업이익률 3사 순위'와 같이 마지막 기간 가로 막대. 순서는 build_preset이 값 내림차순으로 정한다
    return [c.s(p, ratio(c.get("op_income", p), c.get("revenue", p)), "percent", "bar", company=p)
            for p in c.peers], []


def _yoy_heat(c: _Ctx):
    # 둘러보기 '주요 지표 전년 대비 증감' 패널의 행(계열 이름도 같아 dash cite가 화면 행과 맞는다). 값은 그해 값이고
    # 전년 대비 증감은 그리는 쪽·요약 compute가 이웃한 해끼리 계산한다
    return [c.s("매출", c.amount("revenue")), c.s("영업이익", c.amount("op_income")),
            c.s("영업이익률", ratio(c.get("op_income"), c.get("revenue")), "percent"),
            c.s("당기순이익", c.amount("net_income")), c.s("영업활동 현금흐름", c.amount("ocf")),
            c.s("부채비율", ratio(c.get("total_liabilities"), c.get("total_equity")), "percent"),
            c.s("자산총계", c.amount("total_assets")), c.s("현금및현금성자산", c.amount("cash"))], []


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
    "capex_combo": Preset("CapEx·유형자산 감가상각비", "combo", ("capex", "ppe_depreciation"), _capex_combo),
    "peer_opm": Preset("3사 영업이익률 순위", "hbars", ("revenue", "op_income"), _peer_opm, peers=True),
    # 표 모양(열 = 연도, 행 = 지표)이라 지표 타일과 같은 kpis 형식으로 돌려준다
    "yoy_heat": Preset("주요 지표 전년 대비 증감", "kpis", ("revenue", "op_income", "net_income", "ocf",
                                                     "total_liabilities", "total_equity", "total_assets", "cash"),
                       _yoy_heat),
}
assert set(PRESETS) == set(PresetKind.__args__)  # spec의 kind 목록과 맞춘다


def build_preset(cur, kind: PresetKind, company: Company | None, period: Period, basis: Basis, unit: Unit, *,
                 as_of: date | None, same: dict[str, str], data_version_id: int) -> ChartSpec:
    """기본값은 입구(MCP·화면 HTTP)마다 정한다. 회사는 동종사 프리셋에서만 비울 수 있다(빠뜨려도 SKT로 넘어가지 않게)."""
    p = PRESETS[kind]
    if company is None and not p.peers:
        raise InvalidQuery(f"{kind}는 회사(company)가 필요합니다.")
    co = Companies.of(cur)
    listed = co.listed_names()             # 판의 상장사(표 없는 예전 판은 고정 3사, #912)
    if company is not None and company not in listed:
        raise InvalidQuery(f"알 수 없는 회사입니다: {company}")
    if p.peers:
        basis = "consolidated"             # 동종사 비교는 각 사 자회사 포함
    companies = list(listed) if p.peers else [company]
    data = {name: _load(cur, co.code_of(name), list(p.accounts), basis, period, as_of, same) for name in companies}
    # 기간은 적재된 것 전부로 계산하고(전년 값은 기간 라벨로 찾음) 마지막 WINDOW개만 보여 준다
    labels = sorted({label for d in data.values() for m in d.values() for label in m})
    raw, refs = p.build(_Ctx(data, labels, company, unit, tuple(listed)))
    n = 1 if p.chart_type == "hbars" else WINDOW[period]
    series = [Series(name=name, company=co, format=fmt, mark=mark, axis=axis, highlight=p.peers and co == company,
                     points=[Point(value=v.value, cites=list(v.cites), published_date=v.date,
                                   cites_complete=v.value is None or v.complete) for v in pts[-n:]])
              for name, co, fmt, mark, axis, pts in raw]
    if p.chart_type == "hbars":            # 순위: 값 내림차순, 값 없는 회사는 뒤
        series.sort(key=lambda s: (s.points[0].value is None, -(s.points[0].value or 0)) if s.points else (True, 0))
    basis_label = "연결" if basis == "consolidated" else "별도"
    period_label = "연간" if period == "y" else "분기(3개월)"
    # 동종사 수는 판의 상장사 수다. 지금(3사)은 예전 문구 그대로
    peers_label = f"{len(companies)}사"
    who = f"{peers_label} · 각 사 자회사 포함" if p.peers else f"{company} {basis_label}"
    title = p.title.replace("3사", peers_label) if p.peers else f"{company} {p.title}"
    return ChartSpec(
        kind=kind, chart_type=p.chart_type, title=title,
        subtitle=f"{who} · {period_label}", companies=companies, basis=basis, period=period, unit=unit,
        unit_label=UNIT_LABEL[unit], as_of_date=as_of.isoformat() if as_of else None,
        data_version_id=data_version_id, labels=labels[-n:], series=series, reference_lines=refs,
        missing_count=sum(pt.value is None for s in series for pt in s.points),
    )


def chart_cache_key(kind: PresetKind, company: Company | None, period: Period, basis: Basis, unit: Unit,
                    as_of: date | None) -> str:
    """판 단위 차트 저장 키. peer_opm은 늘 연결이라 basis를 통일해 같은 결과를 공유한다."""
    if PRESETS[kind].peers:
        basis = "consolidated"
    return f"{CHART_CACHE_PREFIX}{kind}:{company or ''}:{period}:{basis}:{unit}:{as_of.isoformat() if as_of else ''}"


def cached_preset(opened: OpenVersion, kind: PresetKind, company: Company | None, period: Period, basis: Basis,
                  unit: Unit, *, as_of: date | None) -> ChartSpec:
    """판(OpenVersion)마다 차트 결과를 한 번만 계산해 화면·MCP 입구가 함께 쓴다(#461)."""
    p = PRESETS[kind]
    if company is None and not p.peers:
        raise InvalidQuery(f"{kind}는 회사(company)가 필요합니다.")
    key = chart_cache_key(kind, company, period, basis, unit, as_of)
    deadline = time.monotonic() + opened.max_wait
    return opened.memo(
        key,
        lambda: build_preset(opened.cursor(deadline=deadline),
                             kind, company, period, basis, unit,
                             as_of=as_of, same=xbrl.cached_same_matches(opened, wait_deadline=deadline),
                             data_version_id=opened.version.id),
        prefix_limit=(CHART_CACHE_PREFIX, CHART_CACHE_MAX),
        wait_deadline=deadline,
    )
