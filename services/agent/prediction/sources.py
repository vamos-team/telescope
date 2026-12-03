"""질문 생성의 자료 공급원: retrieval `/mcp` 응답 → 예측모델 입력(학습 때 형태).

학습 입력(`docs/ai/tech-report` 2장)에 맞춘다.
- 재무 격자: DART 재무제표 16계정 × 최근 12분기, 연결, 연초부터 누적 → `query_financials`
- `IR`: IR 발표자료 문장 하나씩 → 문서 검색 조각을 문장으로 나눈다
- `IR_TABLE`: IR 표의 행(항목명 + 칸 값) → 조각에 걸린 원문 표를 `get_document_table`로 열어 행마다
- `NEWS`: 뉴스 헤드라인 → 조각의 첫 문장
- DART 공시 본문·잠정실적 글은 학습 때 문장 입력에 없었다(재무 격자로 들어간다). 넣지 않고 개수만 남긴다

검색 범위(허용 문서·기준 시점·판)는 retrieval이 헤더로 강제한다. 비어도 다른 범위로 다시 찾지 않는다.
"""

import logging
import re
from collections.abc import Callable
from datetime import date
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from prediction.embed import QueryEmbedder
from prediction.pipeline import DocChunk, Fetched, FinRow, Target
from prediction.retrieval import Call, RetrievalClient, RetrievalError
from prediction.schema import FIN_ACCOUNTS, MAX_QUARTERS, SourceType

log = logging.getLogger(__name__)

RETRIEVAL_FAILED = "근거 자료를 조회하지 못했습니다."
# 주장 하나당 검색 조각 수, 주장 수 상한, 열어 볼 원문 표 수와 표마다 행 수
TOP_K = 8
MAX_QUERIES = 12
MAX_TABLES = 8
MAX_TABLE_ROWS = 40
# 문장으로 보지 않는 짧은 조각(쪽 번호, 단위 표시 등)
MIN_SENTENCE_CHARS = 8
# 문서 종류(적재의 doc_type) → 모델 문장 종류. 없는 종류(DART, PRELIM 등)는 넣지 않는다
DOC_TYPE_SOURCE: dict[str, SourceType] = {"IR": "IR", "NEWS": "NEWS"}

_SENTENCE_END = re.compile(r"(?<=[.!?。])\s+|\n+")
_HAS_WORD = re.compile(r"[가-힣A-Za-z]")


def to_fin_rows(resp: dict[str, Any]) -> Fetched:
    """`query_financials` 응답 → FinRow. 값이 없는 칸은 빼고(격자에서 빈칸), cite가 없는 칸은 값만 쓴다."""
    rows: list[FinRow] = []
    no_cite = 0
    for r in resp.get("rows") or []:
        if r.get("value") is None or not r.get("rcept_date"):
            continue
        if r.get("account") not in FIN_ACCOUNTS:
            continue
        if not r.get("cite"):
            no_cite += 1
        rows.append(FinRow(account=r["account"], period=r["quarter"], value=r["value"], cite=r.get("cite"),
                           published_date=date.fromisoformat(r["rcept_date"])))
    warnings = [f"근거 표를 찾지 못한 재무 수치 {no_cite}칸은 인용하지 않습니다"] if no_cite else []
    return Fetched(rows, warnings)


def make_fin_source(client: RetrievalClient, target: Target) -> Callable[[JobContext, Any], Fetched]:
    def fin_source(ctx: JobContext, data_version: Any = None) -> Fetched:
        # 판이 없는 작업은 재무 도구를 부르지 않는다. 이후 "재무 수치가 없어 만들 수 없다"로 실패한다
        if ctx.data_version is None:
            return Fetched([], [])
        args = {"corp_code": target.corp_code, "basis": "consolidated", "max_quarters": MAX_QUARTERS,
                "cumulative": True}

        async def work(call: Call) -> dict[str, Any]:
            return await call("query_financials", args)

        return to_fin_rows(_run(client, ctx, work))

    return fin_source


def split_sentences(text: str) -> list[str]:
    """조각 → 문장. 줄바꿈과 문장 끝(. ! ?)에서 나누고, 글자가 없는 짧은 조각은 버린다."""
    out = []
    for piece in _SENTENCE_END.split(text or ""):
        s = " ".join(piece.split())
        if len(s) >= MIN_SENTENCE_CHARS and _HAS_WORD.search(s):
            out.append(s)
    return out


def is_table_text(hit: dict[str, Any]) -> bool:
    """표만 담은 조각. 적재가 표의 행을 " | "로 이어 붙이므로, 원문 표가 걸렸고 줄마다 " | "가 있으면 표다."""
    lines = [ln for ln in (hit.get("text") or "").splitlines() if ln.strip()]
    return bool(hit.get("table_ids")) and bool(lines) and all(" | " in ln for ln in lines)


def hit_chunks(hit: dict[str, Any]) -> list[DocChunk]:
    """검색 조각 하나 → 모델 문장. IR은 문장마다, 뉴스는 첫 문장(헤드라인)만. 표 조각은 표 행으로 따로 넣는다."""
    source = DOC_TYPE_SOURCE.get(hit.get("doc_type") or "")
    if source is None or is_table_text(hit):
        return []
    sentences = split_sentences(hit.get("text") or "")
    if source == "NEWS":
        sentences = sentences[:1]
    published = date.fromisoformat(hit["published_date"])
    return [DocChunk(cite=hit["cite"], source_type=source, published_date=published, text=s) for s in sentences]


def table_chunks(table: dict[str, Any]) -> list[DocChunk]:
    """`get_document_table` 응답 → 행마다 `IR_TABLE`(text=항목명, values=그 행의 나머지 칸)."""
    if table.get("doc_type") != "IR":
        return []
    published = date.fromisoformat(table["published_date"])
    labels = table.get("row_labels") or []
    out = []
    for r, row in enumerate(table.get("rows") or []):
        cells = [" ".join(str(c).split()) for c in row]
        label = " ".join(str(labels[r]).split()) if r < len(labels) and labels[r] else (cells[0] if cells else "")
        values = [c for c in (cells[1:] if cells and cells[0] == label else cells) if c]
        if not label or not _HAS_WORD.search(label) or not values:
            continue
        out.append(DocChunk(cite=table["cite"], source_type="IR_TABLE", published_date=published, text=label,
                            values=values))
    return out


def claim_queries(claims: list[dict[str, Any]]) -> list[str]:
    """고른 주장의 문장이 검색어다. 같은 문장은 한 번만."""
    seen = dict.fromkeys(" ".join(str(c.get("text") or "").split()) for c in claims)
    return [q for q in seen if q][:MAX_QUERIES]


def make_doc_source(
    client: RetrievalClient, embedder: QueryEmbedder, target: Target
) -> Callable[[JobContext, list[dict[str, Any]], list[dict[str, Any]]], Fetched]:
    def doc_source(ctx: JobContext, allowed_documents: list[dict[str, Any]], claims: list[dict[str, Any]]) -> Fetched:
        # 공용 문서가 허용되지 않았거나 판의 임베딩 모델이 없으면 검색하지 않는다(전체 문서로 되돌리지 않음)
        dv = ctx.data_version
        queries = claim_queries(claims)
        if not ctx.allowed_document_keys or dv is None or not dv.embed or not queries:
            return Fetched([], [])
        try:
            vectors = embedder.encode(dv.embed, queries)
        except Exception:
            log.exception("검색어 임베딩 실패(작업 %s)", ctx.job_id)
            raise PipelineError(RETRIEVAL_FAILED) from None

        async def work(call: Call) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
            hits: dict[tuple[str, str], dict[str, Any]] = {}
            for vec in vectors:
                resp = await call("search_documents", {"query_embedding": vec, "top_k": TOP_K,
                                                       "corp_code": target.corp_code})
                for h in resp.get("hits") or []:
                    hits.setdefault((h.get("doc_version") or "", h.get("text") or ""), h)
            table_ids = list(dict.fromkeys(
                t for h in hits.values() if h.get("doc_type") == "IR" for t in h.get("table_ids") or []))
            tables = [await call("get_document_table", {"table_id": t, "max_rows": MAX_TABLE_ROWS})
                      for t in table_ids[:MAX_TABLES]]
            return list(hits.values()), tables

        hits, tables = _run(client, ctx, work)
        chunks = [c for h in hits for c in hit_chunks(h)] + [c for t in tables for c in table_chunks(t)]
        skipped = sum(1 for h in hits if (h.get("doc_type") or "") not in DOC_TYPE_SOURCE)
        warnings = [f"학습 때 없던 종류의 문서 조각 {skipped}개(공시 본문 등)는 모델에 넣지 않았습니다"] if skipped else []
        return Fetched(chunks, warnings)

    return doc_source


def _run(client: RetrievalClient, ctx: JobContext, work: Callable[[Call], Any]) -> Any:
    try:
        return client.run(ctx, work)
    except RetrievalError as e:
        log.warning("retrieval 조회 실패(작업 %s): %s %s", ctx.job_id, e.code, e.message)
        raise PipelineError(RETRIEVAL_FAILED) from None
