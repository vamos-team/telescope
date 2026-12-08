"""뉴스 기사 낱말 조회. 적재(ingestion-worker loaders/news.py)가 판 DuckDB의 news 스키마에 넣는다.

뉴스는 임베딩하지 않는다. 회사(news.article_corp)와 기준 시점으로 거르고, 제목·요약에 낱말이 있는 기사만 준다.
낱말은 글자 그대로 찾는다(LIKE가 아니라 instr이라 %·_가 와일드카드가 아니다). 본문은 찾지 않는다.
명세: docs/ai/news-market-loading.md 6장, docs/ai/agent-card-plan.md 8장.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from errors import InvalidQuery

MAX_KEYWORDS = 10
MAX_LIMIT = 30
DESCRIPTION_CHARS = 300


def search_news(cur, corp_code: str, keywords: list[str], as_of: date,
                date_from: date | None = None, limit: int = 10) -> list[dict[str, Any]]:
    words = list(dict.fromkeys(w.strip() for w in keywords if w and w.strip()))
    if not words:
        raise InvalidQuery("낱말이 1개 이상 필요합니다.")
    if len(words) > MAX_KEYWORDS:
        raise InvalidQuery(f"낱말은 {MAX_KEYWORDS}개까지입니다.")
    limit = max(1, min(int(limit), MAX_LIMIT))
    hits = " + ".join(
        "CAST(instr(lower(a.title || ' ' || coalesce(a.description, '')), lower(?)) > 0 AS INTEGER)" for _ in words)
    sql = f"""
        SELECT * FROM (
            SELECT a.article_id, a.title, a.publisher, a.published_date, a.published_at, a.url, a.description,
                   a.image_url, ({hits}) AS matched
            FROM news.article a JOIN news.article_corp c ON c.article_id = a.article_id
            WHERE c.corp_code = ? AND a.published_date <= ? AND (? IS NULL OR a.published_date >= ?)
        ) WHERE matched > 0
        ORDER BY matched DESC, published_at DESC, article_id
        LIMIT ?
    """
    rows = cur.execute(sql, [*words, corp_code, as_of, date_from, date_from, limit]).fetchall()
    return [{
        "article_id": aid, "title": title, "publisher": publisher, "published_date": day.isoformat(),
        "url": url, "description": desc[:DESCRIPTION_CHARS] if desc else None, "image_url": image,
        "matched": matched, "cite": f"[news:{aid}]",
    } for aid, title, publisher, day, _at, url, desc, image, matched in rows]
