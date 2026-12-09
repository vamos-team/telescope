"""질문 생성의 자료 공급원: retrieval `/mcp` 응답 → 예측모델 입력(학습 때 형태).

학습 입력(`docs/ai/tech-report` 2장)에 맞춘다.
- 재무 격자: DART 재무제표 16계정 × 최근 12분기, 연결, 연초부터 누적 → `query_financials`
- `IR`: IR 발표자료 문장 하나씩 → 문서 검색 조각을 문장으로 나눈다
- `IR_TABLE`: IR 표의 행(항목명 + 칸 값) → 조각에 걸린 원문 표를 `get_document_table`로 열어 행마다
- `NEWS`: 뉴스 헤드라인 → 조각의 첫 문장
- DART 공시 본문·주석·잠정실적 글은 학습 때 문장 입력에 없었다(재무 격자로 들어간다). 모델에는 넣지 않고,
  LLM 인용 가능 목록(`citable`)에만 넣는다(`DART`, #497). 질문이 공시 본문·주석을 근거로 쓸 수 있다

검색 범위(허용 문서·기준 시점·판)는 retrieval이 헤더로 강제한다. 비어도 다른 범위로 다시 찾지 않는다.
"""

import logging
import re
from collections.abc import Callable
from datetime import date
from typing import Any, NamedTuple

from job_shell.jobs.pipeline import JobContext, PipelineError

from prediction.embed import QueryEmbedder
from prediction.pipeline import CITE_ONLY, ChunkType, DocChunk, Fetched, FinRow, Target
from prediction.retrieval import Call, RetrievalClient, RetrievalError
from prediction.schema import FIN_ACCOUNTS, MAX_QUARTERS, SourceType

log = logging.getLogger(__name__)

RETRIEVAL_FAILED = "근거 자료를 조회하지 못했습니다."
# 주장 하나당 검색 조각 수, 주장 수 상한, 열어 볼 원문 표 수와 표마다 행 수
TOP_K = 8
MAX_QUERIES = 12
MAX_TABLES = 8
MAX_TABLE_ROWS = 40
TABLE_SKIP_CODES = ("TABLE_NOT_FOUND", "DOCUMENT_NOT_ALLOWED")
# 문장으로 보지 않는 짧은 조각(쪽 번호, 단위 표시 등)
MIN_SENTENCE_CHARS = 8
# 문서 종류(적재의 doc_type) → 모델 문장 종류. 없는 종류(DART, PRELIM 등)는 모델에 넣지 않는다
DOC_TYPE_SOURCE: dict[str, SourceType] = {"IR": "IR", "NEWS": "NEWS"}
# 모델에는 넣지 않고 인용 가능 목록에만 넣는 문서 종류(공시 본문·주석, 잠정실적 글)
CITE_ONLY_DOC_TYPES = ("DART", "PRELIM")
# 원문 표의 문서 종류 → 조각 종류. IR 표는 모델 입력, 공시 표(주석 등)는 인용만
TABLE_SOURCE: dict[str, ChunkType] = {"IR": "IR_TABLE", "DART": CITE_ONLY}
# 인용만 하는 조각 하나의 최대 글자 수와 개수 상한
MAX_CITE_ONLY_CHARS = 600
MAX_CITE_ONLY = 40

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
    """대상 회사(target)는 작업마다 정해 공급원을 새로 만든다(`prediction.register`, #497)."""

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
    """검색 조각 하나 → 조각 목록. IR은 문장마다, 뉴스는 첫 문장(헤드라인)만 모델에 넣는다. 표 조각은 표 행으로 따로 넣는다.

    공시 본문·잠정실적 글은 조각 하나를 그대로(`DART`, 인용만) 둔다. 문장으로 나누면 숫자와 기간이 떨어진다.
    """
    doc_type = hit.get("doc_type") or ""
    if is_table_text(hit):
        return []
    published = date.fromisoformat(hit["published_date"])
    if doc_type in CITE_ONLY_DOC_TYPES:
        # 쪽 번호 같은 짧은 조각은 빼고 잇는다. 남기면 표에 없는 숫자가 인용 근거가 된다
        text = " ".join(split_sentences(hit.get("text") or ""))[:MAX_CITE_ONLY_CHARS]
        if not text:
            return []
        return [DocChunk(cite=hit["cite"], source_type=CITE_ONLY, published_date=published, text=text)]
    source = DOC_TYPE_SOURCE.get(doc_type)
    if source is None:
        return []
    sentences = split_sentences(hit.get("text") or "")
    if source == "NEWS":
        sentences = sentences[:1]
    return [DocChunk(cite=hit["cite"], source_type=source, published_date=published, text=s) for s in sentences]


_UNIT_NOTE = re.compile(r"단위\s*[:：]\s*([^\s,)]+)")
_PLAIN_NUMBER = re.compile(r"[+\-−△]?\d[\d,]*(?:\.\d+)?")
# 비율 열에는 표 단위(억원 등)를 붙이지 않는다
_RATIO_COLUMN = re.compile(r"%|YoY|QoQ|증감|비중|률")
# 머리 행의 항목명과 열 이름 모양. 칸 정보(cells)가 없을 때 머리 행을 금액 근거에서 빼는 데 쓴다
_HEADER_LABELS = {"구분", "항목", "내용", "계정", "분류", "기간"}
_COLUMN_NAME = re.compile(r"\d{4}(?:년|Q[1-4])?|[1-4]Q\d{2}|[1-4]분기|YoY|QoQ|.*\D.*")


def _squash(value: Any) -> str:
    return " ".join(str(value or "").split())


def _table_unit(table: dict[str, Any]) -> str:
    """표 단위. retrieval의 unit이 먼저, 없으면 표 안 "(단위: 억원)" 표기."""
    if table.get("unit"):
        return _squash(table["unit"])
    texts = [*(table.get("row_labels") or []), *(c for row in table.get("rows") or [] for c in row)]
    found = next((m for t in texts if (m := _UNIT_NOTE.search(str(t or "")))), None)
    return found.group(1) if found else ""


def _is_header(row: list[str]) -> bool:
    """칸 정보가 없을 때 머리 행인지. 항목명이 비었거나 구분·항목 등이거나, 값이 모두 열 이름 모양(2025, 4Q24, YoY)이다.

    "2025"처럼 쉼표 없는 네 자리 숫자도 열 이름으로 본다. 금액은 보통 쉼표(2,025)로 적힌다.
    """
    values = [v for v in row[1:] if v]
    if not row or not values:
        return False
    return not _HAS_WORD.search(row[0]) or row[0] in _HEADER_LABELS or all(
        _COLUMN_NAME.fullmatch(v) and "," not in v for v in values)


def _column_names(table: dict[str, Any], rows: list[list[str]]) -> dict[int, str]:
    """열 번호 → 열 이름(분기 등). cells의 열 경로가 먼저, 없으면 첫 행이 머리 행일 때 그 행."""
    names = {c["c"]: _squash(" ".join(c.get("col_path") or []) or c.get("period")) for c in table.get("cells") or []
             if c.get("col_path") or c.get("period")}
    if not names:
        head = rows[0] if rows and _is_header(rows[0]) else []
        names = {i: name for i, name in enumerate(head) if i and name}
    # 연도만 적힌 열(2025)은 "2025년"으로 적는다. 숫자 확인이 금액이 아니라 기간으로 읽게 한다
    return {i: re.sub(r"(?<!\d)(\d{4})(?![\dQ년])", r"\1년", name) for i, name in names.items()}


def _with_unit(text: str, column: str, cell_unit: str | None, unit: str) -> str:
    """숫자만 있는 칸에 단위를 붙인다. 이미 단위·기호가 있으면 그대로 둔다."""
    if not _PLAIN_NUMBER.fullmatch(text):
        return text
    if cell_unit:
        return f"{text}{_squash(cell_unit)}"
    return text if _RATIO_COLUMN.search(column) else f"{text}{unit}"


class TableRow(NamedTuple):
    """원문 표의 행 하나. label·values는 모델 입력(학습 때 형태), cite_text는 열 이름·단위를 붙인 인용 글이다."""

    label: str
    values: list[str]
    cite_text: str


def table_rows(table: dict[str, Any]) -> list[TableRow]:
    """`get_document_table` 응답 → 행 목록. 문서 종류와 상관없이 읽는다(IR 표, 공시 주석 표).

    cite_text에는 칸마다 열 이름(분기)과 단위를 붙인다("영업이익 4Q24 2,400억원"). 값이 어느 분기·단위인지 잃으면
    다른 분기 값을 인용해도 숫자 확인을 통과하고, 단위를 쓴 정확한 인용은 걸린다.
    """
    labels = table.get("row_labels") or []
    rows = [[_squash(c) for c in row] for row in table.get("rows") or []]
    columns = _column_names(table, rows)
    unit = _table_unit(table)
    meta = table.get("cells") or []
    # 칸 정보가 있으면 값(value)이 있는 칸만 금액이다(머리 행·글 칸은 value가 없다). 없으면 첫 머리 행을 뺀다
    valued = {(c["r"], c["c"]): c.get("unit") for c in meta if c.get("value") is not None}
    header = 0 if not meta and rows and _is_header(rows[0]) else None
    out = []
    for r, cells in enumerate(rows):
        label = _squash(labels[r]) if r < len(labels) and labels[r] else (cells[0] if cells else "")
        start = 1 if cells and cells[0] == label else 0
        values = [c for c in cells[start:] if c]
        if not label or not _HAS_WORD.search(label) or not values:
            continue
        facts = [" ".join(filter(None, [columns.get(i, ""), _with_unit(v, columns.get(i, ""), valued.get((r, i)), unit)]))
                 for i, v in enumerate(cells)
                 if i >= start and v and r != header and (not meta or (r, i) in valued)]
        # 금액이 없는 행(머리 행 등)은 인용 글에 숫자를 싣지 않는다
        out.append(TableRow(label, values, f"{label} {', '.join(facts)}" if facts else label))
    return out


def table_chunks(table: dict[str, Any]) -> list[DocChunk]:
    """`get_document_table` 응답 → 행마다 조각. IR 표는 `IR_TABLE`(모델 입력), 공시 표(주석 등)는 `DART`(인용만)다.

    모델 입력은 학습 때 형태(text=항목명, values=그 행의 나머지 칸)다. LLM·인용 가능 목록에는 cite_text를 넘긴다.
    """
    source = TABLE_SOURCE.get(table.get("doc_type") or "")
    if source is None:
        return []
    published = date.fromisoformat(table["published_date"])
    return [DocChunk(cite=table["cite"], source_type=source, published_date=published, text=row.label,
                     values=row.values, cite_text=row.cite_text)
            for row in table_rows(table)]


def claim_queries(claims: list[dict[str, Any]]) -> list[str]:
    """고른 주장의 문장이 검색어다. 같은 문장은 한 번만."""
    seen = dict.fromkeys(" ".join(str(c.get("text") or "").split()) for c in claims)
    return [q for q in seen if q][:MAX_QUERIES]


def make_doc_source(
    client: RetrievalClient, embedder: QueryEmbedder, target: Target
) -> Callable[[JobContext, list[dict[str, Any]], list[dict[str, Any]]], Fetched]:
    """대상 회사(target)는 작업마다 정해 공급원을 새로 만든다(`prediction.register`, #497)."""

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
            # IR 표(모델 입력)를 먼저, 공시 표(주석 등, 인용만)를 뒤에 연다
            table_ids = list(dict.fromkeys(
                t for kind in TABLE_SOURCE for h in hits.values() if h.get("doc_type") == kind
                for t in h.get("table_ids") or [] if "#" in t))
            tables = []
            for t in table_ids[:MAX_TABLES]:
                try:
                    tables.append(await call("get_document_table", {"table_id": t, "max_rows": MAX_TABLE_ROWS}))
                except RetrievalError as e:
                    if e.code not in TABLE_SKIP_CODES:
                        raise
            return list(hits.values()), tables

        hits, tables = _run(client, ctx, work)
        chunks = [c for h in hits for c in hit_chunks(h)] + [c for t in tables for c in table_chunks(t)]
        model = [c for c in chunks if c.source_type != CITE_ONLY]
        cite_only = [c for c in chunks if c.source_type == CITE_ONLY]
        warnings = []
        if cite_only:
            warnings.append(f"공시 본문·주석 조각 {len(cite_only)}개는 모델에 넣지 않고 인용 근거로만 씁니다")
        if len(cite_only) > MAX_CITE_ONLY:
            warnings.append(f"인용 근거로만 쓰는 조각 {len(cite_only)}개 중 {MAX_CITE_ONLY}개만 남깁니다")
            cite_only = cite_only[:MAX_CITE_ONLY]
        known = (*DOC_TYPE_SOURCE, *CITE_ONLY_DOC_TYPES)
        skipped = sum(1 for h in hits if (h.get("doc_type") or "") not in known)
        if skipped:
            warnings.append(f"알 수 없는 종류의 문서 조각 {skipped}개는 쓰지 않았습니다")
        return Fetched(model + cite_only, warnings)

    return doc_source


def _run(client: RetrievalClient, ctx: JobContext, work: Callable[[Call], Any]) -> Any:
    try:
        return client.run(ctx, work)
    except RetrievalError as e:
        log.warning("retrieval 조회 실패(작업 %s): %s %s", ctx.job_id, e.code, e.message)
        raise PipelineError(RETRIEVAL_FAILED) from None
