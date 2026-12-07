"""retrieval MCP(`/mcp`) 연결과 표 카드 자료 함수(docs/ai/api-spec.md 3장).

- 범위(작업·기준 시점·데이터 판·허용 문서)는 도구 인자가 아니라 연결 헤더 `X-Scope-*`로 보낸다. 헤더는 job-shell이
  고정한 `ctx.retrieval_scope_headers()`로만 만든다(#332). LLM이나 payload가 정하지 않는다.
- 주소와 키는 질문 생성(`prediction/retrieval.py`)과 같은 환경 변수(`RETRIEVAL_SERVICE_BASE_URL`, `INTERNAL_API_KEY`,
  `RETRIEVAL_TIMEOUT_SECONDS`)를 쓴다.
- 그래프 노드는 동기 함수이고 job-shell은 파이프라인을 작업 스레드에서 돌린다. 그래서 호출마다 `asyncio.run`으로
  비동기 MCP 클라이언트를 한 번 연다.
- 표를 찾지 못하면(`TABLE_NOT_FOUND`, `TABLE_GONE`) 카드를 건너뛴다. 그 밖의 오류는 작업 실패다. 다른 판이나 다른
  표로 대신 찾지 않는다.
- 대시보드 카드는 `build_chart`로 패널을 다시 계산한다(#454). 숫자는 retrieval이 계산한 값만 쓴다.
- 문서 카드는 올린 자료만 `read_uploaded_document`로 읽는다(api-spec 3.7). 준비 결과가 없거나 공용 문서면 카드를 건너뛴다.
- 문서 검색은 `search_documents`(api-spec 3.5)로 허용 공용 문서(IR·공시 본문·뉴스)에서 찾고, 조각에 걸린 원문 표는
  `get_document_table`(3.6)로 열어 열 이름·단위를 붙인 글로 잇는다(#497). 검색어 벡터는 판의 임베딩 모델
  (`ctx.data_version.embed`)로 agent가 만든다. 공용 문서가 허용되지 않았거나 모델이 없으면 검색하지 않는다(폴백 없음).
- 계정 태그는 retrieval `METRICS` ID다(`docs/frontend/canvas-cards.md` D29).
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Callable
from datetime import date
from typing import Any, Protocol

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError
from job_shell.jobs.pipeline import JobContext, PipelineError
from prediction.sources import is_table_text, table_rows

from analysis.sources import (
    CardSkipped,
    ChartSource,
    Chunk,
    DocCardSource,
    DocFigure,
    DocInfo,
    SearchSource,
    TableCell,
    TableSource,
)

FAILED_MESSAGE = "재무 자료 조회에 실패했습니다."
SEARCH_FAILED_MESSAGE = "문서 검색에 실패했습니다."
DOC_FAILED_MESSAGE = "올린 자료 조회에 실패했습니다."
SKIP_CODES = ("TABLE_NOT_FOUND", "TABLE_GONE")
# 올린 자료에서 카드만 건너뛸 오류. 저장소 연결 실패(UPLOAD_STORE_UNAVAILABLE) 등 그 밖의 오류는 작업 실패다
DOC_SKIP_CODES = ("UPLOAD_NOT_READY", "UPLOAD_INVALID", "DOCUMENT_NOT_ALLOWED")
TIMEOUT_SECONDS = 60.0  # 질문 생성 클라이언트와 같은 기본값

# retrieval 회사 이름 → 캔버스 회사 이름. 나머지(SKT, KT, LGU+)는 같다
COMPANY = {"SK브로드밴드": "SKB", "SK텔레콤": "SKT", "LG유플러스": "LGU+"}
# 캔버스 회사 이름 → 문서 검색의 회사 거르기(DART 고유번호). SKB 주장은 SKT 자료도 근거라(company_ok) 거르지 않는다
SEARCH_CORP_CODE = {"SKT": "00159023", "KT": "00190321", "LGU+": "00231363"}
# 적재의 doc_type → 근거 출처. 모르는 종류는 쓰지 않는다
DOC_TYPE_SOURCE = {"IR": "IR", "DART": "공시", "PRELIM": "공시", "NEWS": "뉴스"}
DOC_TYPE_TITLE = {"IR": "IR 자료", "DART": "공시", "PRELIM": "잠정실적 공시", "NEWS": "뉴스"}
# 표를 찾지 못하거나 허용 범위 밖이면 그 표만 건너뛴다. 그 밖의 오류는 작업 실패다
DOC_TABLE_SKIP_CODES = ("TABLE_NOT_FOUND", "DOCUMENT_NOT_ALLOWED")
SEARCH_TOP_K = 8
MAX_TABLES_PER_QUERY = 3
MAX_TABLE_ROWS = 40
MAX_CHUNK_TEXT = 800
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

    def call(self, ctx: JobContext, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """도구 하나를 부르고 구조화된 응답을 돌려준다. 도구 오류는 RetrievalError다."""
        target = self._connect(scope_headers(ctx, self.api_key))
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

    - 공용 문서(`doc_version`이 있음)는 이 도구로 읽지 않는다. 공용 문서 요약 경로(설계 문서 P7)가 정해질 때까지 건너뛴다.
    - 준비 결과의 제목·회사는 응답에 없어 허용 문서에서 가져온다. 제목은 요청에 없어(#134 댓글) 문서 번호로 만든다.
    - 발행일은 허용 문서의 값을 쓴다(expand). 응답의 발행일은 retrieval이 기준 시점과 견줬다.
    """

    def doc_card(ctx: JobContext, doc: dict[str, Any], card: dict[str, Any]) -> DocInfo | None:
        if doc.get("doc_version"):
            raise CardSkipped("PUBLIC_DOC_NOT_SUPPORTED")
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


def no_search(ctx: JobContext, query: str, allowed: list[str], company: str | None = None) -> list:
    """빈 문서 검색 자료 함수. 시험과 문서 검색을 쓰지 않는 구성에서 쓴다. 등록(register)은 document_search_source를 쓴다."""
    return []


NO_SEARCH_WARNING = "문서 검색을 연결하지 않아 캔버스 카드만 근거로 썼습니다."


class QueryEncoder(Protocol):
    """검색어 벡터를 만드는 쪽의 모양. `prediction.embed.QueryEmbedder`가 이 모양이다."""

    def encode(self, embed: str, texts: list[str]) -> list[list[float]]: ...


def document_search_source(client: RetrievalClient, encoder: QueryEncoder) -> SearchSource:
    """문서 검색 자료 함수(`Sources.search`, #497). 허용 공용 문서에서 검색어와 가까운 조각을 찾는다.

    - 범위(허용 문서 키·기준 시점·판·임베딩 모델)는 연결 헤더로만 정한다. 결과가 비어도 다른 범위로 다시 찾지 않는다.
    - 공용 문서가 허용되지 않았거나(`ctx.allowed_document_keys`가 빔) 판의 임베딩 모델이 없으면 검색하지 않는다.
    - 조각에 걸린 원문 표는 앞에서부터 `MAX_TABLES_PER_QUERY`개까지 열어, 행마다 열 이름·단위를 붙인 글을 잇는다.
      표만 담은 조각은 그 글로 바꾼다. 숫자 판단은 이 글을 근거로 코드(verify·estimate)가 한다.
    """
    def search(ctx: JobContext, query: str, allowed: list[str], company: str | None = None) -> list[Chunk]:
        dv = ctx.data_version
        if not ctx.allowed_document_keys or dv is None or not dv.embed or not query.strip():
            return []
        try:
            vector = encoder.encode(dv.embed, [query])[0]
        except Exception as e:  # 모델 서빙 연결 실패 등
            raise PipelineError(SEARCH_FAILED_MESSAGE) from e
        args: dict[str, Any] = {"query_embedding": vector, "top_k": SEARCH_TOP_K}
        if company in SEARCH_CORP_CODE:
            args["corp_code"] = SEARCH_CORP_CODE[company]
        hits = _call_or_fail(client, ctx, "search_documents", args).get("hits") or []

        tables: dict[str, dict[str, Any]] = {}
        for tid in list(dict.fromkeys(t for h in hits for t in h.get("table_ids") or []))[:MAX_TABLES_PER_QUERY]:
            try:
                tables[tid] = client.call(ctx, "get_document_table", {"table_id": tid, "max_rows": MAX_TABLE_ROWS})
            except RetrievalError as e:
                if e.code in DOC_TABLE_SKIP_CODES:
                    continue
                raise PipelineError(SEARCH_FAILED_MESSAGE) from e
            except Exception as e:  # 연결 실패, 시간 초과
                raise PipelineError(SEARCH_FAILED_MESSAGE) from e

        out: list[Chunk] = []
        for h in hits:
            chunk = hit_chunk(h, [tables[t] for t in h.get("table_ids") or [] if t in tables])
            if chunk is not None:
                out.append(chunk)
        return out

    return search


def _call_or_fail(client: RetrievalClient, ctx: JobContext, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    try:
        return client.call(ctx, tool, args)
    except Exception as e:  # 도구 오류(EMBED_MISMATCH 등), 연결 실패, 시간 초과
        raise PipelineError(SEARCH_FAILED_MESSAGE) from e


def table_text(table: dict[str, Any]) -> str:
    """원문 표 → "표 {제목}: 행 열 값단위, …; 행 …". 값은 표 글자 그대로이고 단위만 붙인다."""
    body = "; ".join(r.cite_text for r in table_rows(table))
    if not body:
        return ""
    title = " ".join(str(table.get("title") or "").split())
    return f"표 {title}: {body}" if title else f"표: {body}"


def hit_chunk(hit: dict[str, Any], tables: list[dict[str, Any]]) -> Chunk | None:
    """`search_documents` 조각 하나 → `Chunk`. 모르는 문서 종류, 발행일·cite가 없는 조각은 None이다."""
    doc_type = hit.get("doc_type") or ""
    source = DOC_TYPE_SOURCE.get(doc_type)
    vid = str(hit.get("document_version_id") or "")
    if source is None or not vid or not hit.get("published_date"):
        return None
    text = " ".join((hit.get("text") or "").split())
    table_texts = [t for t in (table_text(tb) for tb in tables) if t]
    if table_texts:
        text = " … ".join(table_texts) if is_table_text(hit) else " … ".join([text, *table_texts])
    text = text[:MAX_CHUNK_TEXT].strip()
    if not text:
        return None
    company = hit.get("company")
    company = COMPANY.get(company, company) if company else None
    section = " ".join(str(hit.get("section") or "").split())
    head = " ".join(x for x in (company, hit.get("period"), DOC_TYPE_TITLE[doc_type]) if x)
    return Chunk(document_version_id=vid, title=f"{head} · {section}" if section else head, source=source,
                 company=company, text=text, published_date=date.fromisoformat(hit["published_date"]))
