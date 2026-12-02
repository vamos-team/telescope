from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, current_scope, leased_version
from agent_mcp.schemas import Basis, FinancialGrid
from stores.duckdb import grid, xbrl
from stores.duckdb.version import OpenVersion


def query_financials(
    corp_code: Annotated[
        str,
        Field(
            description="DART 고유번호(SKT 00159023, KT 00190321, LG유플러스 00231363, "
            "SK브로드밴드 00243988) 또는 회사 이름"
        ),
    ],
    accounts: Annotated[
        list[str] | None,
        Field(description=f"계정 키. 비우면 전부. {', '.join(grid.ACCOUNTS)}"),
    ] = None,
    basis: Annotated[Basis, Field(description="연결 또는 별도")] = "consolidated",
    max_quarters: Annotated[
        int, Field(ge=1, le=40, description="기준 시점까지의 최근 분기 수")
    ] = 12,
    cumulative: Annotated[
        bool,
        Field(
            description="손익·현금흐름을 연초부터의 누적 값으로. false면 그 분기 3개월 값"
        ),
    ] = True,
    compact: Annotated[
        bool, Field(description="true면 행마다 quarter·account·value·cite만 준다")
    ] = False,
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> FinancialGrid:
    """회사 하나의 재무 숫자를 분기별로 본다(예: SKT 매출·영업이익 최근 12분기).
    값은 원 단위 원본이고 찾지 못한 칸은 null이다. 값마다 cite와 공시일(rcept_date)이 붙는다."""
    result = grid.query_grid(
        opened.cursor(),
        corp_code,
        accounts=accounts,
        basis=basis,
        max_quarters=max_quarters,
        as_of=scope.as_of,
        cumulative=cumulative,
        same=xbrl.cached_same_matches(opened),
    )
    return FinancialGrid.from_grid(result, opened.version.id, compact)
