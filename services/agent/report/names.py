"""보고서 카드 이름표(#845, ai-contract 2.21 `appendix[].label` · `basis[].label`).

캔버스 카드에는 제목 칸이 없는 것이 많아(표 · 공용 문서 · 뉴스), 범위가 아는 것과 자료 조회로 이름을 만든다.
- 표: `get_filing_table`의 회사와 표 이름("SKT 연결 손익계산서").
- 공용 문서: 카드 제목, 없으면 문서 키로 만든 이름(`public_title`, 적재가 붙이는 IR 카드 제목과 같다).
- 뉴스: 기사 제목.
- 메모 · 제목이 있는 카드: `card_label`.
대시보드 · 비교 · 시각화는 이름을 알 수 없어 종류 이름을 둔다(화면이 캔버스 카드 이름으로 바꾼다). 읽기에 실패해도 보고서는 만든다.
"""

from __future__ import annotations

import logging
from typing import Any

from job_shell.jobs.pipeline import JobContext

from report.scope import NEWS_PREFIX, Scope, card_label
from summary.documents import public_title

log = logging.getLogger(__name__)


def card_names(ctx: JobContext, scope: Scope, client: Any, sources: Any) -> dict[str, str]:
    """묶음 카드 ID → 이름. 모르면 `card_label`."""
    version_of = {cid: vid for vid, cid in scope.doc_versions.items()}
    article_of = {cid: aid for aid, cid in scope.news_ids.items()}
    names: dict[str, str] = {}
    for cid in scope.bundle.card_ids:
        card = scope.cards[cid]
        name: str | None = None
        try:
            name = _name(ctx, scope, client, sources, card, version_of.get(cid), article_of.get(cid))
        except Exception as e:  # noqa: BLE001 - 이름 하나를 못 읽어도 보고서는 만든다
            log.info("보고서 카드 %s 이름을 읽지 못했습니다(작업 %s): %s", cid, ctx.job_id, type(e).__name__)
        names[cid] = (name or "").strip() or card_label(card)
    return names


def _name(ctx: JobContext, scope: Scope, client: Any, sources: Any, card: dict[str, Any],
          version: str | None, article: str | None) -> str | None:
    if any(isinstance(card.get(k), str) and card[k].strip() for k in ("title", "label", "name")) or card.get("kind") == "memo":
        return card_label(card)
    kind = card.get("kind")
    if kind == "table" and isinstance(card.get("tableId"), str):
        t = client.call(ctx, "get_filing_table", {"table_id": card["tableId"], "max_rows": 1})
        return " ".join(str(x) for x in (t.get("company"), t.get("title")) if x)
    if kind == "doc":
        if article is not None or str(card.get("docId") or "").startswith(NEWS_PREFIX):
            news = getattr(sources, "news", None)
            return news(ctx, article or str(card["docId"]).removeprefix(NEWS_PREFIX)).title if news else None
        if version is not None:
            return public_title(card, scope.documents.get(version, {}))
    return None
