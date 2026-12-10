"""뉴스 실시간 검색(저장 안 함)과 사용자가 고른 기사 원본 저장(다음 적재 배치에서 판에 들어감). 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from collectors import naver_news, news_pages
from loaders import news
from parsers import news as parse

SELECTED_SOURCE = "news_selected"
# 같은 기사의 고정 시각을 읽고 저장하는 동안 다른 고르기가 끼어들지 않게 하는 잠금(기사 키로 나눔, 이 프로세스 안에서만)
_PIN_LOCKS = tuple(threading.Lock() for _ in range(64))


def card(item: dict, article_id: str) -> dict:
    pub = parse.item_publisher(item)
    corp = parse.sources()["corps"].get(item.get("corp_code") or "") or {}
    when = item.get("published_at")
    return {"id": f"news:{article_id}", "kind": "news", "company": corp.get("short", ""), "title": item["title"],
            "publisher": pub["name"] if pub else "", "date": when.astimezone(parse.KST).date().isoformat() if when else "",
            "publishedAt": when.isoformat() if when else None, "summary": item.get("description") or "",
            "figures": [], "url": item.get("url") or "", "tags": []}


def search(query: str, corp_code: str | None = None, display: int = 30, sort: str = "date", creds=None,
           fetch=naver_news._fetch) -> list[dict]:
    data = naver_news.search(query, display=display, sort=sort, creds=creds, fetch=fetch)
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    items = parse.naver_items(raw, {"corp_code": corp_code, "query": query})
    src = data.get("items") or []
    return [{**card(i, parse.url_key(i["url"])), "raw": src[i["raw_index"]]}
            for i in items if parse.item_publisher(i) is not None]


def pin(item: dict, corp_code: str, query: str = "", *, raw_dir: Path, fetch_page: bool = True,
        page_fetch=news_pages._fetch, allowed=news_pages._allowed, now: datetime | None = None) -> dict:
    if corp_code not in parse.sources()["corps"]:
        raise ValueError("등록된 회사가 아닙니다")
    item = item.get("raw") or item
    url = item.get("originallink") or item.get("url") or item.get("link") or ""
    key = parse.url_key(url)
    if not key:
        raise ValueError("기사 주소가 없습니다")
    if parse.publisher_for_url(url) is None:
        raise ValueError("목록 언론사 기사가 아닙니다")
    rel = f"{SELECTED_SOURCE}/{key}.json"
    path = Path(raw_dir) / rel
    record = {"source": SELECTED_SOURCE, "corp_code": corp_code, "query": query, "item": item,
              "collected_at": (now or datetime.now(timezone.utc)).isoformat(), "file": rel}
    page = news_pages.fetch_page(url, raw_dir, fetch=page_fetch, allowed=allowed) if fetch_page else "skipped"
    # 원문 페이지 받기는 잠금 밖에서 하고, 처음 시각을 다시 읽고 저장하는 부분만 기사별로 한 번에 하나씩 한다.
    # 같은 기사를 처음 고르는 요청이 겹쳐도 먼저 저장한 시각이 남는다(뒤 요청은 그 시각을 읽어 유지한다)
    with _PIN_LOCKS[int(key[:8], 16) % len(_PIN_LOCKS)]:
        when = _fixed_time(path) or news.item_published_at(raw_dir, parse.selected_item(record, rel))
        if when:
            record["published_at"] = when.isoformat()
        news_pages._write(path, json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8"))
    return {"articleId": key, "selectedFile": rel, "page": page,
            "publishedDate": when.astimezone(parse.KST).date().isoformat() if when else None}


def _fixed_time(path: Path) -> datetime | None:
    try:
        old = json.loads(path.read_text(encoding="utf-8")).get("published_at")
    except (OSError, ValueError, AttributeError):
        return None
    return parse.parse_time(old) if isinstance(old, str) else None
