"""③ 배치안 확인: LLM이 낸 배치안을 조회 기록과 범위로 확인해 backend 계약(card-plan.md 7.2) 모양으로 바꾼다(설계 6장 ③).

카드는 아래를 모두 지킬 때만 남는다. 아니면 빼고 `meta.droppedPicks`에 센다.
- 표: get_filing_table로 읽은 표(조회 기록)이고, 공시일이 기준 시점 이하, 회사가 문장의 회사, 행·열이 표 범위 안.
- 문서: 허용 문서이고 내용을 읽은 문서(조회 기록), 발행일이 기준 시점 이하, 회사가 문장의 회사.
- 시각화: list_dashboard_panels로 받은 패널. 회사 패널은 문장에 SKT가 있을 때만.
- 뉴스: search_news로 받은 기사이고, 발행일이 기준 시점 이하, 회사가 문장의 회사(#611). 발행일은 research가 기준 시점을
  다시 확인하도록 코드가 싣는다. 캔버스에 같은 기사가 문서 카드(`docId: "news:{기사 ID}"`)로 있으면 건너뛴다.
  search_news_live(네이버)로 받은 기사도 같은 규칙이고, `source: "live"`와 네이버 원본 `item`을 코드가 함께 싣는다(#765).
  판에도 있는 기사는 판 기사로 낸다. 뉴스 카드 상한은 판·네이버 기사를 합쳐 센다.
- 비교: 원본이 남은 표 카드 2장 이상.
- 캔버스에 이미 있는 자료는 다시 내지 않는다(`meta.skippedExisting`).
문장에 뉴스·기사·보도가 있는데 뉴스 카드가 0장이면(캔버스에 이미 있어 건너뛴 경우 빼고) `meta.warnings`에 알린다(#765).
연결은 양 끝이 남은 카드이고 서로 다를 때만 남긴다. 뉴스 카드에 닿는 연결은 뺀다(card-plan.md P9-1). 연결에는 `memo`를
넣지 않는다(설계 9장 N2).
카드 순서는 문서 → 뉴스 → 표 → 비교 → 시각화다. 같은 묶음 안에서는 LLM이 낸 순서를 따른다. 화면 자동 배치가 이 순서와 연결로 놓는다.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from card_plan.models import Interpretation, Ledger, Plan, PlanCard, SeenLiveArticle
from card_plan.tools import PANEL_COMPANY, PEER_PANEL

LIMITS = {"table": 8, "doc": 5, "news": 3, "dash": 3, "compare": 3}
MAX_CARDS, MAX_LINKS = 30, 60  # K6
REASON_CHARS = 200
_ORDER = {"doc": 0, "news": 1, "table": 2, "compare": 3, "dash": 4}
EMPTY = "문장과 관련된 공시 표·문서를 찾지 못했습니다."
NO_PLAN = "배치안을 마무리하지 못했습니다. 문장을 조금 더 구체적으로 써서 다시 시도하세요."
# 문장이 뉴스를 찾아 달라고 했는데 뉴스 카드가 없을 때(#765). 무관한 기사로 채우지 않고 알린다
NO_NEWS = "문장과 관련된 뉴스 기사를 찾지 못했습니다."
NEWS_WORDS = ("뉴스", "기사", "보도")
# 캔버스 카드 필드(같은 자료인지 견줄 때)
_SAME = {"table": "tableId", "dash": "panel", "doc": "docId"}
# 뉴스는 캔버스에 문서 카드(docId = "news:{기사 ID}")로 올라간다(#611)
NEWS_DOC_PREFIX = "news:"
# 네이버 실시간 검색에서 고른 뉴스 카드의 표시(#735 5.1)
LIVE_SOURCE = "live"


def _existing(canvas: dict[str, Any] | None) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for card in (canvas or {}).get("cards") or []:
        if not isinstance(card, dict) or card.get("kind") not in _SAME:
            continue
        value = card.get(_SAME[card["kind"]]) or (card.get("documentId") if card["kind"] == "doc" else None)
        if isinstance(value, str) and value:
            out.add((card["kind"], value))
    return out


def _rcept_date(table_id: str) -> date | None:
    head = table_id.split(":", 1)[0]
    try:
        return date(int(head[:4]), int(head[4:6]), int(head[6:8])) if len(head) == 14 and head.isdigit() else None
    except ValueError:
        return None


class _Check:
    def __init__(self, ledger: Ledger, payload: dict[str, Any], interp: Interpretation, as_of: date,
                 has_version: bool) -> None:
        self.ledger = ledger
        self.interp = interp
        self.as_of = as_of
        self.has_version = has_version
        self.docs = {str(d["document_id"]): d for d in payload.get("allowed_documents") or []
                     if d.get("document_id") is not None}

    def table(self, c: PlanCard) -> dict[str, Any] | None:
        seen = self.ledger.tables.get(c.table_id or "")
        rcept = _rcept_date(c.table_id or "")
        if not self.has_version or seen is None or rcept is None or rcept > self.as_of or seen.rcept_date > self.as_of:
            return None
        if seen.company is not None and seen.company not in self.interp.companies:
            return None
        rows = sorted({r for r in c.rows or [] if isinstance(r, int) and 0 <= r < seen.n_rows})
        cols = sorted({x for x in c.cols or [] if isinstance(x, int) and 0 <= x < seen.n_cols})
        if not rows or not cols:
            return None
        return {"tableId": seen.table_id, "rows": rows, "cols": cols}

    def doc(self, c: PlanCard) -> dict[str, Any] | None:
        d = self.docs.get(c.document_id or "")
        if d is None or c.document_id not in self.ledger.docs:
            return None
        published = d.get("published_date")
        if published is not None and date.fromisoformat(str(published)) > self.as_of:
            return None
        if d.get("company") and d["company"] not in self.interp.companies:
            return None
        return {"documentId": str(c.document_id)}

    def news(self, c: PlanCard) -> dict[str, Any] | None:
        article_id = (c.article_id or "").removeprefix(NEWS_DOC_PREFIX)
        # 판에 있는 기사가 먼저다. 네이버에서도 나온 같은 기사는 판 기사로 낸다(고르기가 필요 없다)
        seen = self.ledger.news.get(article_id) or self.ledger.live.get(article_id)
        if not self.has_version or seen is None or seen.published_date > self.as_of:
            return None
        if seen.company not in self.interp.companies:
            return None
        out: dict[str, Any] = {"articleId": seen.article_id, "publishedDate": seen.published_date.isoformat()}
        if isinstance(seen, SeenLiveArticle):
            # 네이버 기사: research가 company·item으로 고르기(저장)를 하고 그 응답의 발행일로 기준 시점을 다시 본다(#759)
            out |= {"source": LIVE_SOURCE, "company": seen.company, "item": seen.item}
        return out

    def dash(self, c: PlanCard) -> dict[str, Any] | None:
        if not self.has_version or c.panel not in self.ledger.panels:
            return None
        if c.panel != PEER_PANEL and PANEL_COMPANY not in self.interp.companies:
            return None
        return {"panel": c.panel}


def verify(plan: Plan | None, ledger: Ledger, payload: dict[str, Any], interp: Interpretation, as_of: date,
           has_version: bool, warnings: list[str]) -> dict[str, Any]:
    out_warnings = list(warnings)
    if plan is None:
        out_warnings.append(NO_PLAN)
        return {"cards": [], "links": [], "meta": {"warnings": out_warnings, "droppedPicks": 0, "skippedExisting": 0,
                                                   "toolCalls": ledger.calls}}
    check = _Check(ledger, payload, interp, as_of, has_version)
    existing = _existing(payload.get("canvas"))
    dropped = skipped = 0
    news_on_canvas = False  # 고른 뉴스가 이미 캔버스에 있어 건너뛰었는지(그러면 NO_NEWS를 내지 않는다)
    counts = dict.fromkeys(LIMITS, 0)
    seen_keys: set[str] = set()
    seen_items: set[tuple[str, str]] = set()
    kept: list[tuple[PlanCard, dict[str, Any]]] = []
    compares: list[PlanCard] = []

    for c in plan.cards:
        if c.key in seen_keys:
            dropped += 1
            continue
        seen_keys.add(c.key)
        if c.kind == "compare":
            compares.append(c)
            continue
        fields = getattr(check, c.kind)(c)
        if fields is None:
            dropped += 1
            continue
        # 같은 자료인지 견주는 값. 뉴스는 캔버스에서 문서 카드이므로 문서 카드 값으로 견준다
        if c.kind == "news":
            item = ("doc", NEWS_DOC_PREFIX + fields["articleId"])
        else:
            item = (c.kind, next(iter(fields.values())))
        if item in existing:
            skipped += 1
            news_on_canvas |= c.kind == "news"
            continue
        if item in seen_items or counts[c.kind] >= LIMITS[c.kind]:
            dropped += 1
            continue
        seen_items.add(item)
        counts[c.kind] += 1
        kept.append((c, fields))

    table_keys = {c.key for c, _ in kept if c.kind == "table"}
    for c in compares:
        sources = list(dict.fromkeys(s for s in c.sources or [] if s in table_keys))
        if len(sources) < 2 or counts["compare"] >= LIMITS["compare"]:
            dropped += 1
            continue
        counts["compare"] += 1
        kept.append((c, {"sources": sources}))

    kept.sort(key=lambda x: _ORDER[x[0].kind])  # 안정 정렬이라 같은 묶음 안에서는 LLM 순서가 남는다
    kept = kept[:MAX_CARDS]
    # 임시 키는 결과 순서대로 다시 붙인다. 비교 원본·연결은 바뀐 키로 옮긴다
    new_key = {c.key: f"p{i}" for i, (c, _) in enumerate(kept, start=1)}
    cards = []
    for c, fields in kept:
        if c.kind == "compare":
            fields = {"sources": [new_key[s] for s in fields["sources"] if s in new_key]}
        card: dict[str, Any] = {"key": new_key[c.key], "kind": c.kind, **fields}
        reason = (c.reason or "").strip()[:REASON_CHARS]
        if reason:
            card["reason"] = reason
        cards.append(card)

    news_keys = {new_key[c.key] for c, _ in kept if c.kind == "news"}
    links: list[dict[str, str]] = []
    pairs: set[tuple[str, str]] = set()
    for link in plan.links:
        s, t = new_key.get(link.source), new_key.get(link.target)
        if s is None or t is None or s == t or (s, t) in pairs or len(links) >= MAX_LINKS or {s, t} & news_keys:
            continue
        pairs.add((s, t))
        links.append({"source": s, "target": t})

    if not cards:
        out_warnings.append(EMPTY)
    prompt = payload.get("prompt") or ""
    if (has_version and counts["news"] == 0 and not news_on_canvas and any(w in prompt for w in NEWS_WORDS)):
        out_warnings.append(NO_NEWS)
    return {"cards": cards, "links": links,
            "meta": {"warnings": out_warnings, "droppedPicks": dropped, "skippedExisting": skipped,
                     "toolCalls": ledger.calls}}
