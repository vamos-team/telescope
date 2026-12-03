"""retrieval MCP(`/mcp`) 연결과 표 카드 자료 함수(docs/ai/api-spec.md 3장).

- 범위(작업·기준 시점·데이터 판·허용 문서)는 도구 인자가 아니라 연결 헤더 `X-Scope-*`로 보낸다. 값은 작업 요청에서만
  가져오고 LLM이 정하지 않는다.
- 그래프 노드는 동기 함수이고 job-shell은 파이프라인을 작업 스레드에서 돌린다. 그래서 호출마다 `asyncio.run`으로
  비동기 MCP 클라이언트를 한 번 연다.
- 표를 찾지 못하면(`TABLE_NOT_FOUND`, `TABLE_GONE`) 카드를 건너뛴다. 그 밖의 오류는 작업 실패다. 다른 판이나 다른
  표로 대신 찾지 않는다.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError
from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis.sources import CardSkipped, TableCell, TableSource

FAILED_MESSAGE = "재무 자료 조회에 실패했습니다."
SKIP_CODES = ("TABLE_NOT_FOUND", "TABLE_GONE")
TIMEOUT_SECONDS = 30.0

# retrieval 회사 이름 → 캔버스 회사 이름. 나머지(SKT, KT, LGU+)는 같다
COMPANY = {"SK브로드밴드": "SKB"}
BASIS = {"consolidated": "연결", "separate": "별도"}
_QUARTER_END = {(3, 31): 1, (6, 30): 2, (9, 30): 3, (12, 31): 4}

# 표준 계정 → retrieval 계정 키. retrieval `stores/duckdb/grid.py`의 ACCOUNTS를 옮겼다(D29). 그쪽이 바뀌면 함께 바꾼다
ACCOUNT_OF_CONCEPT: dict[str, str] = {
    "ifrs-full_Revenue": "revenue",
    "dart_OperatingIncomeLoss": "op_income",
    "ifrs-full_ProfitLossBeforeTax": "pretax_income",
    "ifrs-full_ProfitLoss": "net_income",
    "ifrs-full_CostOfSales": "cogs",
    "dart_TotalSellingGeneralAdministrativeExpenses": "sga",
    "ifrs-full_SellingGeneralAndAdministrativeExpense": "sga",
    "ifrs-full_DepreciationExpense": "depreciation",
    "ifrs-full_DepreciationAndAmortisationExpense": "depreciation",
    "ifrs-full_AdjustmentsForDepreciationExpense": "depreciation",
    "ifrs-full_InterestExpense": "interest_expense",
    "ifrs-full_FinanceCosts": "interest_expense",
    "ifrs-full_CashFlowsFromUsedInOperatingActivities": "ocf",
    "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": "capex",
    "ifrs-full_PurchaseOfPropertyPlantAndEquipment": "capex",
    "entity00190321_AcquisitionOfIntangibleAssetAndInvestmentPropertyOfCashFlowsFromUsedInInvestingActivities": "capex",
    "ifrs-full_Assets": "total_assets",
    "ifrs-full_Liabilities": "total_liabilities",
    "ifrs-full_Equity": "total_equity",
    "ifrs-full_CashAndCashEquivalents": "cash",
    "ifrs-full_PropertyPlantAndEquipment": "ppe",
    "ifrs-full_Borrowings": "borrowings",
}


class RetrievalError(Exception):
    """retrieval 도구 오류. 본문은 `{"code", "message", ...}`다(api-spec 3.8)."""

    def __init__(self, code: str, body: dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.body = body


def scope_headers(ctx: JobContext, data_version: Mapping[str, Any] | None, api_key: str) -> dict[str, str]:
    """작업 범위 헤더(api-spec 3.1). 허용 문서 목록이 없는 작업(None)은 그 헤더를 빼서 문서 도구가 거절하게 한다."""
    headers = {
        "X-Internal-Api-Key": api_key,
        "X-Scope-Job-Id": ctx.job_id,
        "X-Scope-As-Of-Date": ctx.as_of_date.isoformat(),
    }
    if data_version is not None:
        headers["X-Scope-Data-Version-Id"] = str(data_version["id"])
        headers["X-Scope-Duckdb-Path"] = str(data_version["duckdb_path"])
    if ctx.allowed_document_version_ids is not None:
        headers["X-Scope-Allowed-Document-Ids"] = ",".join(sorted(ctx.allowed_document_version_ids))
    return headers


# 헤더 → MCP 클라이언트가 붙을 대상(URL 전송 또는 시험용 서버 객체)
Connect = Callable[[dict[str, str]], Any]


class RetrievalClient:
    def __init__(self, url: str, api_key: str, *, timeout: float = TIMEOUT_SECONDS, connect: Connect | None = None):
        self.api_key = api_key
        self.timeout = timeout
        self._connect = connect or (lambda headers: StreamableHttpTransport(url, headers=headers))

    @classmethod
    def from_env(cls) -> RetrievalClient:
        """`RETRIEVAL_URL`(예 http://retrieval:8000/mcp/)과 `INTERNAL_API_KEY`를 읽는다."""
        url, key = os.environ.get("RETRIEVAL_URL", "").strip(), os.environ.get("INTERNAL_API_KEY", "").strip()
        if not url or not key:
            raise RuntimeError("RETRIEVAL_URL과 INTERNAL_API_KEY가 필요합니다.")
        return cls(url, key)

    def call(self, ctx: JobContext, data_version: Mapping[str, Any] | None, tool: str,
             args: dict[str, Any]) -> dict[str, Any]:
        """도구 하나를 부르고 구조화된 응답을 돌려준다. 도구 오류는 RetrievalError다."""
        target = self._connect(scope_headers(ctx, data_version, self.api_key))
        return asyncio.run(self._call(target, tool, args))

    async def _call(self, target: Any, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            async with Client(target, timeout=self.timeout) as client:
                result = await client.call_tool(tool, args)
        except ToolError as e:
            raise _retrieval_error(str(e)) from None
        if not isinstance(result.structured_content, dict):
            raise RetrievalError("BAD_RESPONSE", {"code": "BAD_RESPONSE", "message": "구조화된 응답이 없습니다."})
        return result.structured_content


def _retrieval_error(text: str) -> RetrievalError:
    try:
        body = json.loads(text)
    except ValueError:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("code"), str):
        body = {"code": "UNKNOWN", "message": text}
    return RetrievalError(body["code"], body)


def filing_table_source(client: RetrievalClient, tags_by_account: Mapping[str, str] | None = None) -> TableSource:
    """표 카드 자료 함수(`Sources.tables`). `get_filing_table`로 표를 읽어 카드가 고른 행·열의 셀만 돌려준다.

    태그는 표준 계정 → retrieval 계정 키 → `tags_by_account`로 정한다. 대응이 없으면 계정 키를 태그로 쓴다.
    개념 태그 목록의 원본(P8)이 정해지면 그 대응을 넘긴다.
    """

    def tables(ctx: JobContext, data_version: dict[str, Any], card: dict[str, Any]) -> list[TableCell]:
        try:
            table = client.call(ctx, data_version, "get_filing_table", {"table_id": card["tableId"]})
        except RetrievalError as e:
            if e.code in SKIP_CODES:
                raise CardSkipped(e.code) from None
            raise PipelineError(FAILED_MESSAGE) from e
        except Exception as e:  # 연결 실패, 시간 초과
            raise PipelineError(FAILED_MESSAGE) from e
        return table_cells(table, card, tags_by_account or {})

    return tables


def table_cells(table: dict[str, Any], card: dict[str, Any], tags_by_account: Mapping[str, str]) -> list[TableCell]:
    """`get_filing_table` 응답(api-spec 3.3) → 카드가 고른 행·열의 셀. 분기 말이 아닌 열은 분기를 정할 수 없어 뺀다."""
    rows, cols = set(card.get("rows") or []), set(card.get("cols") or [])
    company = COMPANY.get(table["company"], table["company"])
    basis = BASIS.get(table["basis"])
    published = date.fromisoformat(table["rcept_date"])
    periods = {col["c"]: _period(col) for col in table["cols"] if col["c"] in cols}

    out: list[TableCell] = []
    for row in table["rows"]:
        if row["r"] not in rows:
            continue
        account = ACCOUNT_OF_CONCEPT.get(row.get("std_concept") or "") or ACCOUNT_OF_CONCEPT.get(row.get("concept") or "")
        tag = tags_by_account.get(account, account) if account else None
        for c, (period, months) in periods.items():
            if period is None or c >= len(row["values"]):
                continue
            out.append(TableCell(row=row["r"], col=c, label=row["label"], tag=tag, company=company, period=period,
                                 value=row["values"][c], unit=table["unit"], basis=basis, published_date=published,
                                 months=months))
    return out


def _period(col: dict[str, Any]) -> tuple[str | None, int | None]:
    """열 → (분기 'YYYYQn', 기간 길이 개월). 시점 열은 길이가 None이다.
    끝 날짜가 분기 말이 아니거나, 시작일이 없어 길이를 정할 수 없는 기간 열은 (None, None)이다."""
    end = date.fromisoformat(col["end_date"])
    quarter = _QUARTER_END.get((end.month, end.day))
    if quarter is None:
        return None, None
    if col["period_type"] == "instant":
        return f"{end.year}Q{quarter}", None
    if not col.get("start_date"):
        return None, None
    start = date.fromisoformat(col["start_date"])
    months = (end.year - start.year) * 12 + end.month - start.month + 1
    if not 1 <= months <= 12:
        return None, None
    return f"{end.year}Q{quarter}", months
