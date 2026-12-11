from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, current_scope, leased_version
from agent_mcp.schemas import ClosePoint, CurrentPrice, PriceHistory
from errors import InvalidQuery
from stores.companies import Companies
from stores.duckdb import market
from stores.duckdb.version import OpenVersion


def get_price_history(
    corp_code: Annotated[str, Field(description="회사. DART 고유번호(예: 00159023) 또는 판의 대상 회사 이름(예: SKT, SK브로드밴드)")],
    days: Annotated[int, Field(ge=1, le=market.MAX_DAYS, description="가져올 거래일 수(기준 시점 이하 최근 N거래일)")] = 121,
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> PriceHistory:
    """회사 종목과 KOSPI의 일별 종가(오래된 순)와 현재 주가를 준다. 기준 시점 이하 거래일만 쓰고,
    종가가 비었거나 0 이하인 날은 뺀다. current_price는 기준 시점 이하 마지막 종가(단위 원)이고, 시세가 없으면 null이다.
    induty_code는 DART 기업개황의 업종코드(KSIC)이고, 없으면 null이다."""
    corp = Companies.of(opened.cursor()).code_of(corp_code)  # 판의 대상 회사 표(#917). 표 없는 판은 고정 목록
    if corp is None:
        raise InvalidQuery(f"알 수 없는 회사입니다: {corp_code}")
    out = market.price_history(opened.cursor(), corp, scope.as_of, days)
    return PriceHistory(
        data_version_id=opened.version.id, corp_code=corp,
        current_price=CurrentPrice.model_validate(out["current_price"]) if out["current_price"] else None,
        stock=[ClosePoint.model_validate(p) for p in out["stock"]],
        kospi=[ClosePoint.model_validate(p) for p in out["kospi"]],
        induty_code=out["induty_code"],
    )
