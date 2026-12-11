from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, current_scope, leased_version
from stores.duckdb.version import OpenVersion
from viz.presets import cached_preset
from viz.spec import Basis, ChartSpec, Company, Period, PresetKind, Unit

KINDS = (
    "kpis 주요 지표(매출·영업이익·영업이익률·순이익·부채비율·CapEx), perf_combo 매출·영업이익+영업이익률, "
    "margin_lines 영업이익률·순이익률, growth_rev_op 매출·영업이익 전년 대비 성장률, stab_ratios 부채비율·유동비율, "
    "bs_le 부채·자본, cf_act 활동별 현금흐름+FCF(영업현금흐름−CapEx), capex_combo CapEx·유형자산 감가상각비+비율, "
    "peer_opm 마지막 기간 동종사(판의 상장 대상 회사, 지금 3사) 영업이익률 순위(가로 막대), "
    "yoy_heat 주요 지표 연도별 값(매출·영업이익·영업이익률·순이익·영업현금흐름·부채비율·자산총계·현금, 전년 대비 증감용)"
)


def build_chart(
    kind: Annotated[PresetKind, Field(description=f"차트 종류. {KINDS}")],
    company: Annotated[
        Company | None, Field(description="대상 회사 짧은 이름(판의 상장 대상 회사, 지금은 SKT·KT·LGU+). "
                                         "peer_opm 말고는 필수, peer_opm이면 강조할 회사(선택)")
    ] = None,
    period: Annotated[Period, Field(description="y 연간(최근 5년), q 분기 3개월 값(최근 8분기)")] = "y",
    basis: Annotated[Basis, Field(description="연결 또는 별도. peer_opm은 늘 연결")] = "consolidated",
    unit: Annotated[Unit, Field(description="금액 단위: eok 억원, bil 십억원, tril 조원")] = "bil",
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> ChartSpec:
    """회사 재무 차트 스펙(ChartSpec v1)을 만든다. 화면 차트와 같은 계산이다.
    숫자·비율·증감·단위 환산은 코드가 끝냈으니 다시 계산하지 말고 그대로 쓰세요. 점마다 cites(공시 표 셀)와
    published_date가 붙는다. 값이 없는 점은 null이다. cites_complete가 false인 점은 근거가 일부 입력의 것뿐이다."""
    return cached_preset(opened, kind, company, period, basis, unit, as_of=scope.as_of)
