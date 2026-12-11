"""retrieval MCP(`/mcp`) 연결과 표 카드 자료 함수(docs/ai/api-spec.md 3장).

- 범위(작업·기준 시점·데이터 판·허용 문서)는 도구 인자가 아니라 연결 헤더 `X-Scope-*`로 보낸다. 헤더는 job-shell이
  고정한 `ctx.retrieval_scope_headers()`로만 만든다(#332). LLM이나 payload가 정하지 않는다.
- 주소와 키는 질문 생성(`prediction/retrieval.py`)과 같은 환경 변수(`RETRIEVAL_SERVICE_BASE_URL`, `INTERNAL_API_KEY`,
  `RETRIEVAL_TIMEOUT_SECONDS`)를 쓴다.
- 그래프 노드는 동기 함수이고 job-shell은 파이프라인을 작업 스레드에서 돌린다. 그래서 호출마다 `asyncio.run`으로
  비동기 MCP 클라이언트를 한 번 연다. 검토의 문서 검색은 `call_many`로 연결 하나에 여러 호출을 보낸다.
- 표를 찾지 못하면(`TABLE_NOT_FOUND`, `TABLE_GONE`) 카드를 건너뛴다. 그 밖의 오류는 작업 실패다. 다른 판이나 다른
  표로 대신 찾지 않는다.
- 대시보드 카드는 `build_chart`로 패널을 다시 계산한다(#454). 숫자는 retrieval이 계산한 값만 쓴다.
- 문서 카드는 올린 자료만 `read_uploaded_document`로 읽는다(api-spec 3.7). 준비 결과가 없으면 카드를 건너뛴다.
  공용 문서 카드는 expand가 검색 범위 카드로 따로 다룬다.
- 문서 검색은 `search_documents`로 허용된 공용 문서 조각을 찾는다. 질의 임베딩은 예측과 같은 `QueryEmbedder`다.
  조각에 걸린 원문 표는 `get_document_table`로 열어 열 이름·단위를 붙인 글로 잇는다(#497).
  한 회차의 검색은 `search_documents_batch`로 묶어 보낸다. 질의 임베딩은 하나씩 만든다.
  검색어에 기간이 적혀 있으면 `period`로 넘겨 그 기간 문서만 찾는다(`analysis/period.py`).
- 계정 태그는 retrieval `METRICS` ID다(`docs/frontend/canvas-cards.md` D29).
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import time
import urllib.error
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from types import MappingProxyType
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError
from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis import companies
from analysis.period import query_period
from analysis.sources import (
    CardSkipped,
    ChartSource,
    Chunk,
    DocCardSource,
    DocFigure,
    DocInfo,
    SearchDeadlineExceeded,
    SearchManySource,
    SearchSource,
    TableCell,
    TableSource,
)
from prediction.embed import QueryEmbedder
from prediction.model_client import EMBED_TIMEOUT
from prediction.sources import is_table_text, table_rows

log = logging.getLogger(__name__)

FAILED_MESSAGE = "재무 자료 조회에 실패했습니다."
DOC_FAILED_MESSAGE = "올린 자료 조회에 실패했습니다."
SKIP_CODES = ("TABLE_NOT_FOUND", "TABLE_GONE")
# 올린 자료에서 카드만 건너뛸 오류. 저장소 연결 실패(UPLOAD_STORE_UNAVAILABLE) 등 그 밖의 오류는 작업 실패다
DOC_SKIP_CODES = ("UPLOAD_NOT_READY", "UPLOAD_INVALID", "DOCUMENT_NOT_ALLOWED")
TIMEOUT_SECONDS = 60.0  # 질문 생성 클라이언트와 같은 기본값
SEARCH_FAILED = "문서 검색에 실패했습니다."
SEARCH_TOP_K = 8  # 질문 생성과 같다
MAX_BATCH_QUERIES = 32  # search_documents_batch의 상한
# 캔버스 회사 이름 → DART 고유번호(retrieval `stores/companies.py`). SKB는 넣지 않는다: SKB 주장은 SKT 값도
# 근거로 보므로(company_ok) 회사로 좁히지 않고, 다른 회사 조각은 sameCompany 플래그가 막는다
CORP_CODES = {"SKT": "00159023", "KT": "00190321", "LGU+": "00231363"}
# 조각 doc_type → 근거 줄 출처. 공시 원문·잠정실적도 "공시"지만 충분 판정의 공시 숫자로는 세지 않는다(judge.sufficient)
DOC_SOURCE = {"IR": "IR", "DART": "공시", "PRELIM": "공시"}
DOC_KIND = {"IR": "IR 자료", "DART": "공시 원문", "PRELIM": "잠정실적"}
# 조각에 걸린 원문 표(#497). 검색 한 번에 앞에서부터 이만큼 열고, 표마다 이만큼 행을 읽는다
MAX_TABLES_PER_SEARCH = 3
MAX_TABLE_ROWS = 40
MAX_TABLE_TEXT = 800
# 표를 찾지 못하거나 허용 범위 밖이면 그 표만 건너뛴다. 그 밖의 오류는 검색 실패다
DOC_TABLE_SKIP_CODES = ("TABLE_NOT_FOUND", "DOCUMENT_NOT_ALLOWED")

# retrieval 회사 이름 → 캔버스 회사 이름. 나머지(SKT, KT, LGU+)는 같다
COMPANY = {"SK브로드밴드": "SKB"}
BASIS = {"consolidated": "연결", "separate": "별도"}
_QUARTER_END = {(3, 31): 1, (6, 30): 2, (9, 30): 3, (12, 31): 4}

_KT_CAPEX = "entity00190321_AcquisitionOfIntangibleAssetAndInvestmentPropertyOfCashFlowsFromUsedInInvestingActivities"

# retrieval `stores/duckdb/metrics.py`의 METRICS(ID, 이름, 개념)를 옮겼다(D29). 그쪽이 바뀌면 함께 바꾼다.
# 차원 값(asset)은 계정 하나가 아니라 뺐다. XBRL에 없는 계정(mob, dps, payout)은 문서 태그로만 쓰인다
METRICS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("rev", "매출(영업수익)", ("ifrs-full_Revenue", "dart_OperatingRevenue", "ifrs-full_RevenueFromContractsWithCustomers")),
    ("op", "영업이익", ("dart_OperatingIncomeLoss",)),
    ("ni", "당기순이익", ("ifrs-full_ProfitLoss",)),
    ("fee", "지급수수료", ("dart_Commissions",)),
    ("dep", "감가상각비", ("ifrs-full_DepreciationAndAmortisationExpense", "ifrs-full_DepreciationExpense")),
    ("pay", "종업원급여", ("ifrs-full_EmployeeBenefitsExpense",)),
    ("finI", "금융수익", ("ifrs-full_FinanceIncome",)),
    ("finC", "금융비용", ("ifrs-full_FinanceCosts",)),
    ("tax", "법인세비용", ("ifrs-full_IncomeTaxExpenseContinuingOperations",)),
    ("A", "자산총계", ("ifrs-full_Assets",)),
    ("L", "부채총계", ("ifrs-full_Liabilities",)),
    ("E", "자본총계", ("ifrs-full_Equity",)),
    ("cash", "현금및현금성자산", ("ifrs-full_CashAndCashEquivalents",)),
    ("curA", "유동자산", ("ifrs-full_CurrentAssets",)),
    ("curL", "유동부채", ("ifrs-full_CurrentLiabilities",)),
    ("ppe", "유형자산", ("ifrs-full_PropertyPlantAndEquipment",)),
    ("intg", "무형자산", ("ifrs-full_IntangibleAssetsOtherThanGoodwill",)),
    ("cfo", "영업활동 현금흐름", ("ifrs-full_CashFlowsFromUsedInOperatingActivities",)),
    ("cfi", "투자활동 현금흐름", ("ifrs-full_CashFlowsFromUsedInInvestingActivities",)),
    ("cff", "재무활동 현금흐름", ("ifrs-full_CashFlowsFromUsedInFinancingActivities",)),
    ("ppeDep", "유형자산 감가상각비", ("ifrs-full_DepreciationPropertyPlantAndEquipment",)),
    # KT 연결은 회사 확장 개념(_KT_CAPEX). 이름에 IntangibleAsset이 있지만 유형자산 취득이다(retrieval api-spec 4.4)
    ("capex", "CapEx(유형자산 취득)", ("ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", _KT_CAPEX)),
    ("mob", "이동전화수익", ()),
    ("dps", "주당 배당금", ()),
    ("payout", "배당성향", ()),
)
# 검토가 쓰는 계정 태그 목록(`Sources.tags`). 주제 태그(ai_dc 등)의 위치는 보류다(D29, 설계 문서 P8)
METRIC_TAGS: tuple[dict[str, str], ...] = tuple({"tag": mid, "name": name} for mid, name, _ in METRICS)
# XBRL 개념 → METRICS ID. 표 카드 셀의 태그로 쓴다
METRIC_OF_CONCEPT: dict[str, str] = {c: mid for mid, _, concepts in METRICS for c in concepts}


class RetrievalError(Exception):
    """retrieval 도구 오류. 본문은 `{"code", "message", ...}`다(api-spec 3.8)."""

    def __init__(self, code: str, body: dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.body = body


def scope_headers(ctx: JobContext, api_key: str) -> dict[str, str]:
    """내부 키와 작업 범위 헤더. 범위는 job-shell의 `ctx.retrieval_scope_headers()`가 만든다(판·허용 문서가 없으면 뺀다)."""
    return {"X-Internal-Api-Key": api_key, **ctx.retrieval_scope_headers()}


# 헤더 → MCP 클라이언트가 붙을 대상(URL 전송 또는 시험용 서버 객체)
Connect = Callable[[dict[str, str]], Any]


class RetrievalClient:
    def __init__(self, url: str, api_key: str, *, timeout: float = TIMEOUT_SECONDS, connect: Connect | None = None):
        self.api_key = api_key
        self.timeout = timeout
        self._connect = connect or (lambda headers: StreamableHttpTransport(url, headers=headers))

    @classmethod
    def from_env(cls) -> RetrievalClient:
        """`RETRIEVAL_SERVICE_BASE_URL`(예 http://retrieval:8000)과 `INTERNAL_API_KEY`를 읽는다. 연결 주소는 그 뒤의 `/mcp`다."""
        base = os.environ.get("RETRIEVAL_SERVICE_BASE_URL", "").strip()
        key = os.environ.get("INTERNAL_API_KEY", "").strip()
        if not base or not key:
            raise RuntimeError("RETRIEVAL_SERVICE_BASE_URL과 INTERNAL_API_KEY가 필요합니다.")
        timeout = float(os.environ.get("RETRIEVAL_TIMEOUT_SECONDS") or TIMEOUT_SECONDS)
        return cls(f"{base.rstrip('/')}/mcp", key, timeout=timeout)

    def call(
        self, ctx: JobContext, tool: str, args: dict[str, Any], *, timeout: float | None = None
    ) -> dict[str, Any]:
        """도구 하나를 부르고 구조화된 응답을 돌려준다. 도구 오류는 RetrievalError다."""
        eff_timeout = self.timeout if timeout is None else min(self.timeout, timeout)
        if eff_timeout <= 0:
            raise TimeoutError("남은 시간 예산을 넘겼습니다.")
        target = self._connect(scope_headers(ctx, self.api_key))
        return asyncio.run(self._call(target, tool, args, eff_timeout))

    async def _call(self, target: Any, tool: str, args: dict[str, Any], timeout: float) -> dict[str, Any]:
        async def _run() -> Any:
            async with Client(target, timeout=timeout) as client:
                return await client.call_tool(tool, args)

        try:
            result = await asyncio.wait_for(_run(), timeout=timeout)
        except ToolError as e:
            raise _retrieval_error(str(e)) from None
        return _structured(result)

    def call_many(
        self, ctx: JobContext, calls: list[tuple[str, dict[str, Any]]], *, deadline_at: float | None = None
    ) -> list[dict[str, Any] | RetrievalError]:
        """연결 하나로 도구를 차례로 부른다. 도구 오류는 그 자리에 RetrievalError로 담는다.
        시간 예산(deadline_at)이 다 되면 거기까지의 응답만 돌려준다."""
        if not calls or (deadline_at is not None and deadline_at <= time.monotonic()):
            return []
        target = self._connect(scope_headers(ctx, self.api_key))
        return asyncio.run(self._call_many(target, calls, deadline_at))

    async def _call_many(
        self, target: Any, calls: list[tuple[str, dict[str, Any]]], deadline_at: float | None
    ) -> list[dict[str, Any] | RetrievalError]:
        def budget() -> float:
            return self.timeout if deadline_at is None else min(self.timeout, deadline_at - time.monotonic())

        out: list[dict[str, Any] | RetrievalError] = []
        async with Client(target, timeout=max(budget(), 0.001)) as client:
            for tool, args in calls:
                timeout = budget()
                if timeout <= 0:
                    break
                try:
                    out.append(_structured(await asyncio.wait_for(client.call_tool(tool, args), timeout=timeout)))
                except ToolError as e:
                    out.append(_retrieval_error(str(e)))
        return out


def _structured(result: Any) -> dict[str, Any]:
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


def filing_table_source(client: RetrievalClient) -> TableSource:
    """표 카드 자료 함수(`Sources.tables`). `get_filing_table`로 표를 읽어 카드가 고른 행·열의 셀만 돌려준다.

    태그는 행의 표준 계정(없으면 개념)에 대응하는 METRICS ID다. 대응이 없으면 태그를 두지 않는다.
    """

    def tables(ctx: JobContext, data_version: dict[str, Any], card: dict[str, Any]) -> list[TableCell]:
        # 판 헤더는 ctx(서버가 고정한 값)에서 만든다. data_version 인자는 expand가 판 유무를 확인한 값이다
        try:
            table = client.call(ctx, "get_filing_table", {"table_id": card["tableId"]})
        except RetrievalError as e:
            if e.code in SKIP_CODES:
                raise CardSkipped(e.code) from None
            raise PipelineError(FAILED_MESSAGE) from e
        except Exception as e:  # 연결 실패, 시간 초과
            raise PipelineError(FAILED_MESSAGE) from e
        return table_cells(table, card)

    return tables


def table_cells(table: dict[str, Any], card: dict[str, Any]) -> list[TableCell]:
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
        tag = METRIC_OF_CONCEPT.get(row.get("std_concept") or "") or METRIC_OF_CONCEPT.get(row.get("concept") or "")
        for c, (period, months) in periods.items():
            if period is None or c >= len(row["values"]):
                continue
            out.append(TableCell(row=row["r"], col=c, label=row["label"], tag=tag, company=company, period=period,
                                 value=row["values"][c], unit=table["unit"], basis=basis, published_date=published,
                                 months=months))
    return out


def _period(col: dict[str, Any]) -> tuple[str | None, int | None]:
    """열 → (분기 'YYYYQn', 기간 길이 개월). 시점 열은 길이가 None이다.
    끝 날짜가 분기 말이 아니거나, 시작일이 없거나 그달 1일이 아니어서 길이를 정할 수 없는 기간 열은 (None, None)이다."""
    end = date.fromisoformat(col["end_date"])
    quarter = _QUARTER_END.get((end.month, end.day))
    if quarter is None:
        return None, None
    if col["period_type"] == "instant":
        return f"{end.year}Q{quarter}", None
    if not col.get("start_date"):
        return None, None
    start = date.fromisoformat(col["start_date"])
    if start.day != 1:
        return None, None  # 예: 설립일부터의 기간. 월 단위 길이로 다른 열과 견줄 수 없다
    months = (end.year - start.year) * 12 + end.month - start.month + 1
    if not 1 <= months <= 12:
        return None, None
    return f"{end.year}Q{quarter}", months


def uploaded_document_source(client: RetrievalClient) -> DocCardSource:
    """문서 카드 자료 함수(`Sources.doc_card`). 올린 자료의 준비 결과를 `read_uploaded_document`로 읽는다.

    - 준비 결과의 제목·회사는 응답에 없어 허용 문서에서 가져온다. 제목은 요청에 없어(#134 댓글) 문서 번호로 만든다.
    - 발행일은 허용 문서의 값을 쓴다(expand). 응답의 발행일은 retrieval이 기준 시점과 견줬다.
    """

    def doc_card(ctx: JobContext, doc: dict[str, Any], card: dict[str, Any]) -> DocInfo | None:
        try:
            body = client.call(ctx, "read_uploaded_document", {"document_version_id": doc["document_version_id"]})
        except RetrievalError as e:
            if e.code in DOC_SKIP_CODES:
                raise CardSkipped(e.code) from None
            raise PipelineError(DOC_FAILED_MESSAGE) from e
        except Exception as e:  # 연결 실패, 시간 초과
            raise PipelineError(DOC_FAILED_MESSAGE) from e
        raw = body.get("figures") or []
        figures = doc_figures(raw)
        return DocInfo(
            title=f"올린 자료 {doc['document_id']}", source="사내 자료", company=doc.get("company"),
            summary=body.get("summary"), figures=figures, skipped_figures=len(raw) - len(figures),
            tags=[t for t in body.get("tags") or [] if isinstance(t, str) and t],
        )

    return doc_card


def doc_figures(figures: list[dict[str, Any]]) -> list[DocFigure]:
    """응답 수치 → `DocFigure`. 값이 없거나 모양이 틀린 수치는 뺀다. cite 번호(`#f{번호}`)는 응답 순서라 index로 남긴다."""
    out: list[DocFigure] = []
    for i, f in enumerate(figures):
        if not isinstance(f, dict):
            continue
        try:
            out.append(DocFigure(label=f.get("label"), value=f.get("value"), unit=f.get("unit"), period=f.get("period"),
                                 index=i))
        except ValueError:
            continue
    return out


def chart_source(client: RetrievalClient) -> ChartSource:
    """대시보드 카드 자료 함수(`Sources.charts`). `build_chart`(docs/ai/visualization.md 5장)로 패널을 다시 계산한다.
    인자가 맞지 않으면(`INVALID_QUERY`) 카드를 건너뛴다. 그 밖의 오류는 작업 실패다."""

    def charts(ctx: JobContext, args: dict[str, str]) -> dict[str, Any]:
        try:
            return client.call(ctx, "build_chart", args)
        except RetrievalError as e:
            if e.code == "INVALID_QUERY":
                raise CardSkipped(e.code) from None
            raise PipelineError(FAILED_MESSAGE) from e
        except Exception as e:  # 연결 실패, 시간 초과
            raise PipelineError(FAILED_MESSAGE) from e

    return charts


def _accepts_timeout(fn: Any) -> bool:
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == "timeout" or p.kind == inspect.Parameter.VAR_KEYWORD for p in params)


def _is_timeout(exc: BaseException) -> bool:
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, TimeoutError):
            return True
        if isinstance(cur, urllib.error.URLError) and isinstance(cur.reason, TimeoutError):
            return True
        cur = cur.__cause__ or cur.__context__
    return False


def _embed(embedder: QueryEmbedder, ctx: JobContext, query: str, deadline_at: float | None,
           with_timeout: bool) -> list[float]:
    embed = ctx.data_version.embed
    rem: float | None = None
    if deadline_at is not None:
        rem = deadline_at - time.monotonic()
        if rem <= 0:
            raise SearchDeadlineExceeded()
    try:
        if rem is not None and with_timeout:
            return embedder.encode(embed, [query], timeout=rem)[0]
        return embedder.encode(embed, [query])[0]
    except Exception as e:
        if deadline_at is not None and (
            isinstance(e, SearchDeadlineExceeded)
            or (_is_timeout(e) and ((rem is not None and rem < EMBED_TIMEOUT) or time.monotonic() >= deadline_at))
        ):
            raise SearchDeadlineExceeded() from e
        log.exception("검색어 임베딩 실패(작업 %s)", ctx.job_id)
        raise PipelineError(SEARCH_FAILED) from e


def document_search(client: RetrievalClient, embedder: QueryEmbedder) -> SearchSource:
    """문서 검색 자료 함수(`Sources.search`). 허용된 공용 문서 조각을 `search_documents`로 찾는다.

    - 허용 공용 문서가 없거나 판에 임베딩 모델이 없으면 부르지 않는다(경고는 expand가 남긴다). 다른 범위로 되돌리지 않는다.
    - versions가 있으면 허용 keys를 그 부분집합으로 줄인 ctx로 범위 헤더를 만든다. 줄이기만 하므로 범위 강제는 그대로다.
      사용자가 이은 문서라 회사로도 기간으로도 다시 거르지 않는다.
    - 검색어에 기간이 적혀 있으면 그 기간 문서만 찾는다. 결과가 없어도 기간을 빼고 다시 찾지 않는다.
    - timeout(재검색 남은 시간 예산)이 있으면 임베딩·MCP 호출 전에 확인하고 각 호출 제한 시간에도 반영한다.
      예산 소진으로 멈추면 SearchDeadlineExceeded를 던져 기존 판정으로 마무리하게 한다.
    - 그 밖의 임베딩·retrieval 오류는 모두 작업 실패다.
    """
    embed_with_timeout = _accepts_timeout(embedder.encode)
    call_with_timeout = _accepts_timeout(client.call)

    def search(
        ctx: JobContext,
        query: str,
        company: str | None,
        versions: list[str] | None,
        *,
        timeout: float | None = None,
    ) -> list[Chunk]:
        keys = ctx.allowed_document_keys
        if versions is not None:
            keys = {v: keys[v] for v in versions if v in keys}
        dv = ctx.data_version
        if not keys or dv is None or not dv.embed:
            return []
        deadline_at = None if timeout is None else time.monotonic() + timeout
        vec = _embed(embedder, ctx, query, deadline_at, embed_with_timeout)
        args: dict[str, Any] = {"query_embedding": vec, "top_k": SEARCH_TOP_K}
        scoped = ctx
        if versions is not None:
            scoped = replace(ctx, allowed_document_keys=MappingProxyType(keys))
        elif company in (codes := companies.codes_by_name(CORP_CODES)):
            args["corp_code"] = codes[company]
        if versions is None and (period := query_period(query, ctx.as_of_date)):
            args["period"] = period
        call_rem: float | None = None
        if deadline_at is not None:
            call_rem = deadline_at - time.monotonic()
            if call_rem <= 0:
                raise SearchDeadlineExceeded()
        try:
            if call_rem is not None and call_with_timeout:
                body = client.call(scoped, "search_documents", args, timeout=call_rem)
            else:
                body = client.call(scoped, "search_documents", args)
            raw_hits = body.get("hits")
            if not isinstance(raw_hits, list):
                raise ValueError("search_documents 응답에 hits 목록이 없습니다.")
            tables = _open_tables(client, scoped, raw_hits, deadline_at, call_with_timeout)
            return [c for h in raw_hits
                    if (c := hit_chunk(h, [tables[t] for t in _table_ids(h) if t in tables]))]
        except Exception as e:  # 도구 오류(EMBED_MISMATCH 등), 응답 계약 위반, 연결 실패, 시간 초과
            client_timeout = getattr(client, "timeout", TIMEOUT_SECONDS)
            if deadline_at is not None and (
                isinstance(e, SearchDeadlineExceeded)
                or (_is_timeout(e) and ((call_rem is not None and call_rem < client_timeout) or time.monotonic() >= deadline_at))
            ):
                raise SearchDeadlineExceeded() from e
            log.warning("문서 검색 실패(작업 %s): %s", ctx.job_id, e)
            raise PipelineError(SEARCH_FAILED) from e

    return search


def document_search_many(client: RetrievalClient, embedder: QueryEmbedder) -> SearchManySource:
    """`document_search`를 요청 여러 개에 대해 한다. 결과는 하나씩 부른 것과 같다.

    범위(허용 문서)가 같은 요청은 연결 하나를 쓰고, 회사와 기간까지 같으면 `search_documents_batch` 한 번으로 찾는다.
    원문 표는 범위마다 한 번씩만 연다.
    """
    embed_with_timeout = _accepts_timeout(embedder.encode)

    def search_many(
        ctx: JobContext,
        requests: list[tuple[str, str | None, list[str] | None]],
        *,
        timeout: float | None = None,
    ) -> list[list[Chunk]]:
        dv = ctx.data_version
        if dv is None or not dv.embed:
            return [[] for _ in requests]
        out: list[list[Chunk] | None] = [[] for _ in requests]
        deadline_at = None if timeout is None else time.monotonic() + timeout
        vectors: dict[str, list[float]] = {}
        scopes: dict[tuple[str, ...] | None, dict[tuple[str | None, str | None], list[int]]] = {}
        for i, (query, company, versions) in enumerate(requests):
            keys = ctx.allowed_document_keys
            if versions is not None:
                keys = {v: keys[v] for v in versions if v in keys}
            if not keys:
                continue
            if query not in vectors:
                vectors[query] = _embed(embedder, ctx, query, deadline_at, embed_with_timeout)
            scope = None if versions is None else tuple(keys)
            corp = companies.codes_by_name(CORP_CODES).get(company) if versions is None else None
            period = query_period(query, ctx.as_of_date) if versions is None else None
            scopes.setdefault(scope, {}).setdefault((corp, period), []).append(i)
            out[i] = None
        try:
            for scope, by_filter in scopes.items():
                scoped = ctx if scope is None else replace(
                    ctx, allowed_document_keys=MappingProxyType({v: ctx.allowed_document_keys[v] for v in scope}))
                batches = [(key, idx[n:n + MAX_BATCH_QUERIES])
                           for key, idx in by_filter.items() for n in range(0, len(idx), MAX_BATCH_QUERIES)]
                calls = []
                for (corp, period), idx in batches:
                    args: dict[str, Any] = {"query_embeddings": [vectors[requests[i][0]] for i in idx],
                                            "top_k": SEARCH_TOP_K}
                    if corp:
                        args["corp_code"] = corp
                    if period:
                        args["period"] = period
                    calls.append(("search_documents_batch", args))
                responses = client.call_many(scoped, calls, deadline_at=deadline_at)
                if len(responses) < len(calls):
                    raise SearchDeadlineExceeded()
                hits: dict[int, list[Any]] = {}
                for (_, idx), body in zip(batches, responses):
                    if isinstance(body, RetrievalError):
                        raise body
                    results = body.get("results")
                    if not isinstance(results, list) or len(results) != len(idx) \
                            or not all(isinstance(r, list) for r in results):
                        raise ValueError("search_documents_batch 응답의 results가 요청과 맞지 않습니다.")
                    hits.update(zip(idx, results))
                tables = _open_many(client, scoped, list(hits.values()), deadline_at)
                for i, raw in hits.items():
                    own = {t: tables[t] for t in _wanted_tables(raw) if t in tables}
                    out[i] = [c for h in raw if (c := hit_chunk(h, [own[t] for t in _table_ids(h) if t in own]))]
            return out
        except Exception as e:
            if deadline_at is not None and (
                isinstance(e, SearchDeadlineExceeded)
                or (_is_timeout(e) and (timeout < client.timeout or time.monotonic() >= deadline_at))
            ):
                raise SearchDeadlineExceeded(out) from e
            log.warning("문서 검색 실패(작업 %s): %s", ctx.job_id, e)
            raise PipelineError(SEARCH_FAILED) from e

    return search_many


def _wanted_tables(hits: list[Any]) -> list[str]:
    """검색 한 번의 조각에서 열 원문 표. 앞에서부터 MAX_TABLES_PER_SEARCH개."""
    return list(dict.fromkeys(t for h in hits if isinstance(h, dict) and h.get("doc_type") in DOC_SOURCE
                              for t in _table_ids(h) if "#" in t))[:MAX_TABLES_PER_SEARCH]


def _open_many(client: RetrievalClient, ctx: JobContext, searches: list[list[Any]],
               deadline_at: float | None) -> dict[str, dict[str, Any]]:
    ids = list(dict.fromkeys(t for hits in searches for t in _wanted_tables(hits)))
    responses = client.call_many(
        ctx, [("get_document_table", {"table_id": t, "max_rows": MAX_TABLE_ROWS}) for t in ids],
        deadline_at=deadline_at)
    out: dict[str, dict[str, Any]] = {}
    for tid, body in zip(ids, responses):
        if not isinstance(body, RetrievalError):
            out[tid] = body
        elif body.code not in DOC_TABLE_SKIP_CODES:
            raise body
    return out


def _table_ids(hit: Any) -> list[str]:
    ids = hit.get("table_ids") if isinstance(hit, dict) else None
    return [t for t in ids if isinstance(t, str) and t] if isinstance(ids, list) else []


def _open_tables(client: RetrievalClient, ctx: JobContext, hits: list[Any], deadline_at: float | None,
                 with_timeout: bool) -> dict[str, dict[str, Any]]:
    """조각에 걸린 원문 표를 `get_document_table`(api-spec 3.6)로 연다(#497). 검색 범위와 같은 ctx로 부른다.

    표는 근거 글을 보태는 것이라, 재검색 시간 예산이 다 되면 남은 표를 열지 않고 멈춘다(작업 실패가 아니다).
    없는 표·허용 범위 밖 표는 건너뛴다. 그 밖의 오류는 부르는 쪽이 검색 실패로 바꾼다.
    """
    out: dict[str, dict[str, Any]] = {}
    for tid in _wanted_tables(hits):
        args = {"table_id": tid, "max_rows": MAX_TABLE_ROWS}
        try:
            if deadline_at is not None:
                rem = deadline_at - time.monotonic()
                if rem <= 0:
                    break
                out[tid] = client.call(ctx, "get_document_table", args, timeout=rem) if with_timeout \
                    else client.call(ctx, "get_document_table", args)
            else:
                out[tid] = client.call(ctx, "get_document_table", args)
        except RetrievalError as e:
            if e.code not in DOC_TABLE_SKIP_CODES:
                raise
    return out


def _keeps_cells(original: str, joined: str) -> bool:
    cells = (" ".join(c.split()) for ln in original.splitlines() for c in ln.split(" | "))
    return all(c in joined for c in cells if c not in ("", "-", "－"))


def table_text(table: dict[str, Any]) -> str:
    """원문 표 → "표 {제목}: 행 열 값단위, …; 행 …". 값은 표 글자 그대로이고 열 이름과 단위만 붙인다(#497)."""
    rows = table_rows(table)
    if all(r.cite_text == r.label for r in rows):
        return ""
    body = "; ".join(r.cite_text for r in rows)
    title = " ".join(str(table.get("title") or "").split())
    return f"표 {title}: {body}" if title else f"표: {body}"


def hit_chunk(hit: dict[str, Any], tables: list[dict[str, Any]] | None = None) -> Chunk | None:
    """`search_documents` hit(api-spec 3.5) → 조각. 모르는 종류(뉴스 등)나 빈 글은 None.

    tables는 이 조각에 걸린 원문 표다(#497). 열 이름·단위를 붙인 표 글을 잇고, 표만 담은 조각(행을 " | "로 이은 글)은
    원래 칸이 모두 표 글에 남을 때만 그 표 글로 바꾼다. 숫자가 어느 기간·단위인지 남아야 판정과 분해추정이 쓸 수 있다.
    """
    if not isinstance(hit, dict):
        raise ValueError("search_documents hit 형식이 잘못되었습니다.")
    doc_type = hit.get("doc_type")
    if doc_type not in DOC_SOURCE or not (hit.get("text") or "").strip():
        return None
    text = hit["text"]
    extra = [t for t in (table_text(tb) for tb in tables or []) if t]
    if extra:
        joined = " … ".join(extra)[:MAX_TABLE_TEXT]
        text = joined if is_table_text(hit) and _keeps_cells(text, joined) else f"{text} … {joined}"
    title = " ".join(filter(None, [hit.get("company"), DOC_KIND[doc_type], hit.get("period")]))
    return Chunk(document_version_id=hit["document_version_id"], title=title, source=DOC_SOURCE[doc_type],
                 company=hit.get("company"), text=text, published_date=date.fromisoformat(hit["published_date"]))
