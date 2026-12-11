"""보고서 범위와 카드 값(docs/ai/agent-report.md 6.2 ①).

묶음 카드에서 허용 목록(표·공용 문서·뉴스 기사·대시보드 패널 → 카드 ID)을 만들고, 요약 에이전트의 `expand`로 카드 값을
억원 근거 줄로 펼친다. 도구는 이 허용 목록 밖 ID를 받지 않는다. 요약·애널리스트 카드의 글은 LLM에 주지 않는다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis import companies as request_companies
from report.bundles import AI_KINDS, Bundle, bundle_of
from summary.charts import chart_options
from summary.documents import public_kind
from summary.expand import EMPTY_EVIDENCE_MESSAGE, SummarySources, expand

log = logging.getLogger(__name__)

COMPANIES = ("SKT", "KT", "LGU+")


def opinion_companies() -> tuple[str, ...]:
    """참고 의견을 받을 수 있는 회사: 상장 3사와 요청의 새 상장사(#917)."""
    return request_companies.names(COMPANIES, listed_only=True)

UPLOAD_DOC_WARNING = "업로드 문서 카드는 보고서 근거로 쓰지 않았습니다."
NO_EVIDENCE_WARNING = "펼칠 수 있는 근거 카드가 없어 숫자 없이 보고서를 썼습니다."
NEWS_PREFIX = "news:"


@dataclass
class Scope:
    """묶음 하나의 범위. 사전의 값은 모두 묶음 카드 ID다."""

    bundle: Bundle
    cards: dict[str, dict[str, Any]]
    table_ids: dict[str, str] = field(default_factory=dict)      # tableId → 표 카드(비교·차트 원본 포함)
    doc_versions: dict[str, str] = field(default_factory=dict)   # documentVersionId → 공용 문서 카드
    news_ids: dict[str, str] = field(default_factory=dict)       # 기사 ID → 뉴스 카드
    panels: dict[str, str] = field(default_factory=dict)         # 대시보드 카드 ID → 패널 ID
    documents: dict[str, dict[str, Any]] = field(default_factory=dict)  # documentVersionId → 허용 문서(공용 문서만)
    lines: dict[str, dict[str, Any]] = field(default_factory=dict)
    chart_options: list[dict[str, Any]] = field(default_factory=list)
    companies: list[str] = field(default_factory=list)          # 묶음에 나온 회사(SKT·KT·LGU+ 차례)
    warnings: list[str] = field(default_factory=list)


def build_scope(ctx: JobContext, payload: dict[str, Any], sources: SummarySources) -> Scope:
    """요청 묶음으로 범위를 만든다. 근거를 하나도 펼치지 못해도 실패하지 않는다(글·인용만으로 쓸 수 있다)."""
    canvas = payload.get("canvas") or {}
    bundle = bundle_of(canvas, [str(c) for c in payload.get("bundle_card_ids") or []],
                       str(payload.get("bundle_name") or ""))
    cards = {str(c["id"]): c for c in canvas.get("cards") or [] if isinstance(c, dict) and c.get("id") in
             set(bundle.card_ids)}
    allowed_ids = ctx.allowed_document_version_ids or frozenset()
    allowed = {str(d.get("document_id")): d for d in payload.get("allowed_documents") or []
               if d.get("document_version_id") in allowed_ids}
    scope = Scope(bundle=bundle, cards=cards)
    companies: set[str] = set()
    evidence: list[str] = []

    for cid in bundle.card_ids:
        c = cards[cid]
        kind = c.get("kind")
        if kind == "table" and isinstance(c.get("tableId"), str) and c["tableId"].strip():
            scope.table_ids.setdefault(c["tableId"], cid)
        elif kind == "doc":
            doc_id = str(c.get("docId") or "")
            if doc_id.startswith(NEWS_PREFIX):
                scope.news_ids[doc_id.removeprefix(NEWS_PREFIX)] = cid
            else:
                doc = allowed.get(doc_id)
                if doc is None:
                    continue
                if public_kind(doc) is None:
                    if UPLOAD_DOC_WARNING not in scope.warnings:
                        scope.warnings.append(UPLOAD_DOC_WARNING)
                    continue  # 업로드 문서는 펼치지도 인용하지도 않는다
                scope.doc_versions[str(doc["document_version_id"])] = cid
                scope.documents[str(doc["document_version_id"])] = doc
                if doc.get("company") in opinion_companies():
                    companies.add(doc["company"])
        elif kind == "dash" and isinstance(c.get("panel"), str):
            scope.panels[cid] = c["panel"]
        if cid in bundle.evidence_ids:
            evidence.append(cid)

    expanded: dict[str, Any] = {}
    try:
        expanded = expand(ctx, {**payload, "selected_card_ids": evidence}, sources)
    except PipelineError as e:
        if str(e) != EMPTY_EVIDENCE_MESSAGE:
            raise
        scope.warnings.append(NO_EVIDENCE_WARNING)
    scope.lines = {cite: ln for cite, ln in (expanded.get("lines") or {}).items() if ln.get("cardId") in cards}
    scope.chart_options = chart_options(scope.lines, expanded.get("dash_charts") or [])
    scope.warnings.extend(w for w in expanded.get("warnings") or [] if w not in scope.warnings)
    allowed = opinion_companies()
    companies.update(ln.get("company") for ln in scope.lines.values() if ln.get("company") in allowed)
    scope.companies = [c for c in allowed if c in companies]
    return scope


def card_label(card: dict[str, Any]) -> str:
    for key in ("title", "label", "name"):
        if isinstance(card.get(key), str) and card[key].strip():
            return card[key].strip()
    if card.get("kind") == "memo":
        return next((ln.strip() for ln in str(card.get("text") or "").splitlines() if ln.strip()), "메모")
    return str(card.get("kind") or "카드")


def bundle_cards_view(scope: Scope) -> list[dict[str, Any]]:
    """`list_bundle_cards` 도구 결과. AI 카드는 ID와 종류만 준다(그 글을 LLM에 주지 않는다). 메모만 글을 준다."""
    article_of = {cid: aid for aid, cid in scope.news_ids.items()}
    version_of = {cid: vid for vid, cid in scope.doc_versions.items()}
    view: list[dict[str, Any]] = []
    for cid in scope.bundle.card_ids:
        c = scope.cards[cid]
        kind = c.get("kind")
        if kind in AI_KINDS:
            view.append({"cardId": cid, "kind": kind})
            continue
        item: dict[str, Any] = {"cardId": cid, "kind": kind, "label": card_label(c)}
        if kind == "memo":
            item["text"] = str(c.get("text") or "")
        if kind == "table":
            item.update({k: c[k] for k in ("tableId", "rows", "cols") if k in c})
        if kind in ("compare", "chart"):
            item["sources"] = [s for s in c.get("sources") or [] if isinstance(s, str)]
        if cid in version_of:
            item["documentVersionId"] = version_of[cid]
        if cid in article_of:
            item["articleId"] = article_of[cid]
        if cid in scope.panels:
            item["panel"] = scope.panels[cid]
        view.append(item)
    return view
