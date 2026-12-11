"""① 입력 준비: 고른 카드(또는 회사·연도) → Jupeter 입력과 요약 근거. docs/ai/agent-analyst-view.md 2장.

모델에는 대상 회사의 기준 시점 이전 IR 문장·IR 표 행·뉴스 헤드라인만 넣는다(최대 160개). 다른 회사 자료와 상한 밖 문장은
모델에 넣지 않고 요약 근거(evidence)로만 남긴다. 범위(기준 시점·허용 문서·판)는 retrieval이 헤더로 강제하고, 비어도
다른 범위로 다시 찾지 않는다.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis import companies
from analyst.core import AnalystInput
from prediction.pipeline import (
    COMPANY_ALIASES,
    COMPANY_TARGETS,
    MAX_CHUNKS,
    Target,
    FinRow,
    _company_key,
    bn,
    build_fin_grid,
    select_chunks,
)
from prediction.retrieval import Call, RetrievalClient, RetrievalError
from prediction.schema import FIN_ACCOUNTS, MAX_QUARTERS, PredictionInput, SourceType
from prediction.signals import ACCOUNT_NAMES
from prediction.sources import RETRIEVAL_FAILED, TABLE_SKIP_CODES, split_sentences, table_chunks, to_fin_rows

log = logging.getLogger(__name__)

NO_FIN_MESSAGE = "기준 시점 이전 재무 수치가 없어 애널리스트 의견을 만들 수 없습니다."
NO_TEXT_MESSAGE = "모델에 넣을 기준 시점 이전 IR·뉴스 문장이 없어 애널리스트 의견을 만들 수 없습니다."
NO_DATA_VERSION_MESSAGE = "재무 데이터 판이 없어 애널리스트 의견을 만들 수 없습니다."

PRICE_DAYS = 121
MAX_UNITS = 60          # IR 문서 하나에서 읽는 쪽 수
MAX_UNIT_PARTS = 5      # 쪽 하나를 이어 읽는 횟수(한 번에 6,000자)
MAX_TABLES = 8          # IR 문서 하나에서 여는 원문 표 수
MAX_TABLE_ROWS = 40
NEWS_RECENT_LIMIT = 30  # 카드 없이 실행할 때 모으는 최근 기사 수
NEWS_RECENT_DAYS = 365
MAX_EVIDENCE_CHARS = 4000  # 근거 줄 하나(같은 cite)의 글자 수 상한
STOCK_ACCOUNTS = frozenset({"total_assets", "total_liabilities", "total_equity", "cash", "ppe", "borrowings"})

# 고른 카드 중 모델에 넣지 않는 종류 → 사유(meta.skippedCards.reason)
SKIP_KINDS = {
    "memo": "MEMO_NOT_USED",
    "summary": "SUMMARY_NOT_SUPPORTED",
    "analyst_view": "ANALYST_VIEW_NOT_SUPPORTED",
}
CORP_COMPANY = {"00159023": "SKT", "00190321": "KT", "00231363": "LGU+", "00243988": "SKB"}
_TABLE_MARK = re.compile(r"^(\[VLM[^\]]*\]\s*)?\[원문 표 [^\]]+\]")


@dataclass(frozen=True)
class Piece:
    """근거 한 조각: 모델 문장 후보이자 요약 근거 글. text·values는 모델 입력, cite_text는 요약에 넘기는 글이다."""

    card_id: str | None
    company: str | None  # 캔버스 회사 이름(SKT·KT·LGU+·SKB)
    cite: str
    source: str  # 요약에 보일 출처: IR, 뉴스
    chunk_type: SourceType
    published: date
    text: str
    values: list[str] | None
    cite_text: str


@dataclass
class Read:
    """retrieval에서 읽은 자료."""

    fin: Any
    price: dict[str, Any]
    docs: dict[str, tuple[list[str], list[dict[str, Any]]]]  # document_version_id → (IR 문장, 원문 표)
    doc_errors: dict[str, str]  # document_version_id → 오류 코드
    news: list[dict[str, Any]]  # 기사 목록. 카드 경로는 get_news_articles, 카드 없는 경로는 search_news 응답


def _target(company: str) -> Target:
    """대상 회사의 예측모델 입력. 지금 4곳은 고정 표, 요청의 새 상장사(#917)는 요청의 종목코드·이름으로 만든다.
    새 회사의 업종코드(induty_code)는 비워 두고, 입력을 만들 때 판의 기업개황 값(get_price_history)으로 채운다(#943)."""
    key = COMPANY_ALIASES.get(company, company)
    if key in COMPANY_TARGETS:
        return COMPANY_TARGETS[key]
    found = companies.find(key)
    if found is None or not found.listed or not found.enabled:
        raise PipelineError(f"애널리스트 의견을 지원하지 않는 회사입니다: {company}")
    return Target(found.stock_code or "", found.name, "", found.corp_code)


def _induty_code(target: Target, price: dict[str, Any]) -> str | None:
    """예측모델 업종코드. 고정 표 값이 먼저이고, 새 회사만 판 값(get_price_history)을 쓴다. 빈 값은 None."""
    if target.induty_code:
        return target.induty_code
    code = price.get("induty_code")
    if not isinstance(code, str):
        return None
    return code.strip() or None


def _same_company(name: Any, key: str) -> bool:
    """자료의 회사가 대상 회사와 같은 예측 대상인지. 지금 4곳은 예전 규칙(SKB는 SKT와 같은 대상), 요청의 새 회사(#917)는
    이름이 같을 때만이다. 모르는 회사(이름 없음 포함)는 어느 대상과도 같지 않다."""
    target = _company_key(key)
    if target is not None:
        return _company_key(name) == target
    return isinstance(name, str) and name.strip() == key and companies.find(key) is not None


def _news_company(corp_codes: list[str], key: str) -> str:
    """기사에 걸린 회사 중 대상 회사(같은 종목이면 SKB 포함)가 있으면 그것, 아니면 첫 회사."""
    by_code = companies.names_by_code(CORP_COMPANY)
    names = [by_code[c] for c in corp_codes if c in by_code]
    target = _target(key)
    for name in names:
        if name == key or COMPANY_TARGETS.get(name) is target:
            return key
    return names[0] if names else ""


# ---------- retrieval 읽기


async def _read_ir_document(call: Call, version_id: str) -> tuple[list[str], list[dict[str, Any]]]:
    """IR 문서 하나의 쪽별 문장과 원문 표. 표 자리 표시와 짧은 조각은 문장에서 뺀다."""
    units = (await call("list_document_units", {"document_version_id": version_id})).get("units") or []
    sentences: list[str] = []
    table_ids: list[str] = []
    for unit in units[:MAX_UNITS]:
        start = 0
        for _ in range(MAX_UNIT_PARTS):
            part = await call("get_document_unit", {"document_version_id": version_id, "unit_id": unit["unit_id"],
                                                    "start_char": start})
            sentences += [s for s in split_sentences(part.get("text") or "") if not _TABLE_MARK.match(s)]
            table_ids += [t for t in part.get("table_ids") or [] if "#" in t]
            if not part.get("truncated") or part.get("next_start_char") is None:
                break
            start = part["next_start_char"]
    tables: list[dict[str, Any]] = []
    for table_id in list(dict.fromkeys(table_ids))[:MAX_TABLES]:
        try:
            tables.append(await call("get_document_table", {"table_id": table_id, "max_rows": MAX_TABLE_ROWS}))
        except RetrievalError as e:
            if e.code not in TABLE_SKIP_CODES:
                raise
    return list(dict.fromkeys(sentences)), tables


def _fetch(client: RetrievalClient, ctx: JobContext, target: Target, version_ids: list[str],
           news_ids: list[str], recent_news: bool, as_of: date) -> Read:
    async def work(call: Call) -> Read:
        fin = await call("query_financials", {"corp_code": target.corp_code, "basis": "consolidated",
                                              "max_quarters": MAX_QUARTERS, "cumulative": True})
        price = await call("get_price_history", {"corp_code": target.corp_code, "days": PRICE_DAYS})
        docs: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}
        doc_errors: dict[str, str] = {}
        for vid in version_ids:
            try:
                docs[vid] = await _read_ir_document(call, vid)
            except RetrievalError as e:
                if e.code != "DOCUMENT_NOT_ALLOWED":
                    raise
                doc_errors[vid] = e.code
        news: list[dict[str, Any]] = []
        if news_ids:
            news = (await call("get_news_articles", {"article_ids": news_ids})).get("articles") or []
        if recent_news:
            news = (await call("search_news", {
                "corp_code": target.corp_code, "limit": NEWS_RECENT_LIMIT,
                "date_from": (as_of - timedelta(days=NEWS_RECENT_DAYS)).isoformat()})).get("articles") or []
        return Read(to_fin_rows(fin), price, docs, doc_errors, news)

    try:
        return client.run(ctx, work)
    except RetrievalError as e:
        log.warning("애널리스트 입력 조회 실패(작업 %s): %s %s", ctx.job_id, e.code, e.message)
        raise PipelineError(RETRIEVAL_FAILED) from None


# ---------- 조각 만들기


def _ir_pieces(card_id: str | None, company: str | None, published: date, vid: str,
               sentences: list[str], tables: list[dict[str, Any]]) -> list[Piece]:
    cite = f"[doc:{vid}]"
    out = [Piece(card_id, company, cite, "IR", "IR", published, s, None, s) for s in sentences]
    for chunk in (c for t in tables for c in table_chunks(t)):
        out.append(Piece(card_id, company, cite, "IR", chunk.source_type, published, chunk.text, chunk.values,
                         chunk.cite_text or " ".join([chunk.text, *(chunk.values or [])])))
    return out


def _headline(title: str) -> str:
    return " ".join((title or "").split())


def _news_piece(card_id: str | None, company: str, article: dict[str, Any], cite: str | None = None) -> Piece | None:
    title = _headline(article.get("title") or "")
    if not title or not article.get("published_date"):
        return None
    return Piece(card_id, company, cite or article["cite"], "뉴스", "NEWS", date.fromisoformat(article["published_date"]),
                 title, None, title)


# ---------- 조립


def _evidence(pieces: list[Piece], as_of: date) -> dict[str, dict[str, Any]]:
    """cite마다 한 줄. 모델에 넣지 않은 조각도 요약 근거로는 남긴다. 같은 cite의 글은 줄을 바꿔 잇고 상한에서 자른다."""
    lines: dict[str, dict[str, Any]] = {}
    for p in pieces:
        if p.published > as_of:
            continue
        line = lines.setdefault(p.cite, {"cite": p.cite, "cardId": p.card_id, "company": p.company, "source": p.source,
                                         "publishedDate": p.published.isoformat(), "text": ""})
        if p.cite_text and p.cite_text not in line["text"].split("\n"):
            joined = f"{line['text']}\n{p.cite_text}" if line["text"] else p.cite_text
            line["text"] = joined if len(joined) <= MAX_EVIDENCE_CHARS else line["text"]
    return {c: line for c, line in lines.items() if line["text"]}


def _fin_evidence(rows: list[FinRow], as_of: date, company: str) -> dict[str, dict[str, Any]]:
    grid = build_fin_grid(rows, as_of, NO_FIN_MESSAGE)
    last = grid.periods[-1]
    periods = [p for p in grid.periods if p in {f"{int(last[:4]) - 1}{last[4:]}", last}]
    lines: dict[str, dict[str, Any]] = {}
    for period in periods:
        for account in FIN_ACCOUNTS:
            r = grid.picked.get((account, period))
            if r is None or not r.cite or r.cite in lines:
                continue
            flow = "" if account in STOCK_ACCOUNTS else "누계 "
            lines[r.cite] = {"cite": r.cite, "cardId": None, "company": company, "source": "공시",
                             "publishedDate": r.published_date.isoformat(),
                             "text": f"{ACCOUNT_NAMES[account]} {period} {flow}{bn(r.value):,}십억원"}
    return lines


def _price_input(price: dict[str, Any], as_of: date) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    current = price.get("current_price")
    if current is not None and date.fromisoformat(current["date"]) > as_of:
        current = None
    history = {k: [{"date": p["date"], "close": p["close"]} for p in price.get(k) or []] for k in ("stock", "kospi")}
    return current, (history if history["stock"] or history["kospi"] else None)


def _assemble(as_of: date, key: str, target: Target, fetched: Read, pieces: list[Piece],
              skipped: list[dict[str, str]], used_card_ids: list[str]) -> AnalystInput:
    grid = build_fin_grid(fetched.fin.items, as_of, NO_FIN_MESSAGE)
    warnings = [*fetched.fin.warnings, *grid.warnings]
    current, history = _price_input(fetched.price, as_of)

    target_pieces = [p for p in pieces if p.published <= as_of and _same_company(p.company, key)]
    seen: set[tuple[str, str, tuple[str, ...]]] = set()
    candidates: list[dict[str, Any]] = []
    owner: dict[str, Piece] = {}
    for p in target_pieces:
        dedupe = (p.cite, p.text, tuple(p.values or ()))
        if dedupe in seen:
            continue
        seen.add(dedupe)
        chunk_id = f"c_{len(candidates) + 1:03d}"
        candidates.append({"chunk_id": chunk_id, "source_type": p.chunk_type, "published_date": p.published,
                           "text": p.text, "values": p.values})
        owner[chunk_id] = p
    if not candidates:
        raise PipelineError(NO_TEXT_MESSAGE)
    if len(candidates) > MAX_CHUNKS:
        warnings.append(f"문장 {len(candidates)}개 중 {MAX_CHUNKS}개만 모델에 들어갑니다. 나머지는 요약 근거로만 씁니다")
        candidates = select_chunks(candidates, as_of)
    chunk_map = {c["chunk_id"]: {"cite": owner[c["chunk_id"]].cite, "cardId": owner[c["chunk_id"]].card_id,
                                 "text": owner[c["chunk_id"]].cite_text} for c in candidates}

    inp = PredictionInput.model_validate({
        "stock_code": target.stock_code,
        "stock_name": target.stock_name,
        "as_of_date": as_of,
        "induty_code": _induty_code(target, fetched.price),
        "input_1_dashboard": {"quarters": grid.periods, "is_ytd": [True] * len(grid.periods), "fin_grid": grid.fin_grid},
        "input_2_chunks": candidates,
        "price_history": history,
    })
    return AnalystInput(inp=inp, evidence=_evidence(pieces, as_of), current_price=current, skipped=skipped,
                        used_card_ids=used_card_ids, missing_inputs=[], warnings=list(dict.fromkeys(warnings)),
                        chunks=chunk_map)


def _require_scope(ctx: JobContext) -> date:
    if ctx.as_of_date is None:
        raise PipelineError("기준 시점이 없어 애널리스트 의견을 만들 수 없습니다.")
    if ctx.data_version is None:
        raise PipelineError(NO_DATA_VERSION_MESSAGE)
    return ctx.as_of_date


def build_analyst_input(ctx: JobContext, payload: dict[str, Any], client: RetrievalClient) -> AnalystInput:
    """캔버스에서 고른 카드 → AnalystInput(`ANALYST_VIEW`). 모델에 넣지 않는 카드는 사유와 함께 skipped에 남긴다."""
    as_of = _require_scope(ctx)
    company = payload["company"]
    key = COMPANY_ALIASES.get(company, company)
    target = _target(company)
    cards = {c["id"]: c for c in (payload.get("canvas") or {}).get("cards") or [] if isinstance(c, dict) and c.get("id")}
    allowed = {d["document_id"]: d for d in payload.get("allowed_documents") or [] if d.get("document_id")}
    keys = ctx.allowed_document_keys or {}

    skipped: list[dict[str, str]] = []
    ir_cards: list[tuple[str, dict[str, Any]]] = []
    news_cards: dict[str, str] = {}  # 요청한 기사 ID → 카드 ID
    for cid in dict.fromkeys(payload.get("selected_card_ids") or []):
        card = cards.get(cid)
        if card is None:
            skipped.append({"cardId": cid, "reason": "CARD_NOT_FOUND"})
            continue
        kind = card.get("kind")
        if kind in SKIP_KINDS:
            skipped.append({"cardId": cid, "reason": SKIP_KINDS[kind]})
        elif kind != "doc":
            skipped.append({"cardId": cid, "reason": "UNSUPPORTED_KIND"})
        elif str(card.get("docId") or "").startswith("news:"):
            news_cards.setdefault(str(card["docId"]).removeprefix("news:"), cid)
        else:
            doc = allowed.get(card.get("docId"))
            version = doc.get("document_version_id") if doc else None
            if doc is None or version not in (ctx.allowed_document_version_ids or frozenset()):
                skipped.append({"cardId": cid, "reason": "DOC_NOT_ALLOWED"})
            elif not doc.get("doc_version"):
                skipped.append({"cardId": cid, "reason": "UPLOAD_NOT_USED"})
            elif date.fromisoformat(str(doc["published_date"])) > as_of:
                skipped.append({"cardId": cid, "reason": "DOC_AFTER_AS_OF"})
            elif not str(doc["doc_version"]).startswith("ir:") or version not in keys:
                skipped.append({"cardId": cid, "reason": "UNSUPPORTED_KIND"})
            else:
                ir_cards.append((cid, doc))

    fetched = _fetch(client, ctx, target, [d["document_version_id"] for _, d in ir_cards], list(news_cards), False, as_of)

    pieces: list[Piece] = []
    used: list[str] = []
    for cid, doc in ir_cards:
        vid = doc["document_version_id"]
        if vid not in fetched.docs:
            skipped.append({"cardId": cid, "reason": "DOC_NOT_ALLOWED"})
            continue
        got = _ir_pieces(cid, doc.get("company"), date.fromisoformat(str(doc["published_date"])), vid, *fetched.docs[vid])
        if got:
            pieces += got
            used.append(cid)
        else:
            skipped.append({"cardId": cid, "reason": "DOC_EMPTY"})
    resolved: set[str] = set()
    for article in fetched.news:
        requested = next((r for r in article.get("requested_ids") or [] if r in news_cards), None)
        card_id = news_cards[requested] if requested else None
        cite = f"[news:{requested}]" if requested else None
        piece = _news_piece(card_id, _news_company(article.get("corp_codes") or [], key), article, cite)
        if card_id is None or piece is None or piece.published > as_of:
            continue
        resolved.add(card_id)
        pieces.append(piece)
        if card_id not in used:
            used.append(card_id)
    skipped += [{"cardId": cid, "reason": "NEWS_NOT_FOUND"} for cid in news_cards.values() if cid not in resolved]

    ordered = [c for c in dict.fromkeys(payload.get("selected_card_ids") or []) if c in used]
    return _assemble(as_of, key, target, fetched, pieces, skipped, ordered)


def build_company_input(ctx: JobContext, payload: dict[str, Any], client: RetrievalClient) -> AnalystInput:
    """카드 없이 회사·연도로 실행(`ANALYST_INSIGHT`): 허용 문서 중 대상 회사 IR 문서와 그 회사 최근 뉴스를 모은다."""
    as_of = _require_scope(ctx)
    company = payload["company"]
    key = COMPANY_ALIASES.get(company, company)
    target = _target(company)
    keys = ctx.allowed_document_keys or {}
    docs = [d for d in payload.get("allowed_documents") or []
            if _same_company(d.get("company"), key) and str(d.get("doc_version") or "").startswith("ir:")
            and d.get("document_version_id") in keys and date.fromisoformat(str(d["published_date"])) <= as_of]

    fetched = _fetch(client, ctx, target, [d["document_version_id"] for d in docs], [], True, as_of)

    pieces: list[Piece] = []
    for doc in docs:
        vid = doc["document_version_id"]
        if vid in fetched.docs:
            pieces += _ir_pieces(None, key, date.fromisoformat(str(doc["published_date"])), vid, *fetched.docs[vid])
    for article in fetched.news:
        piece = _news_piece(None, key, article)
        if piece is not None and piece.published <= as_of:
            pieces.append(piece)
    ai = _assemble(as_of, key, target, fetched, pieces, [], [])
    ai.evidence.update({c: line for c, line in _fin_evidence(fetched.fin.items, as_of, key).items() if c not in ai.evidence})
    return ai
