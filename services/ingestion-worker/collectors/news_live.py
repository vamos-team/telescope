"""뉴스 실시간 검색(저장 안 함)과 사용자가 고른 기사 원본 저장(다음 적재 배치에서 판에 들어감). 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import gzip
import json
import logging
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path

from collectors import naver_news, news_pages
from loaders import news
from parsers import news as parse

logger = logging.getLogger(__name__)

SELECTED_SOURCE = "news_selected"

# 실시간 검색 결과 썸네일 찾기(#820). 검색 응답을 늦추지 않도록 검색과 따로 부른다. 값은 실측해 조정한다(결정 기록).
THUMBNAIL_WORKERS = 8            # 동시에 받을 원문 페이지 수
THUMBNAIL_DEADLINE_SECONDS = 10.0  # 한 번 호출에서 전체로 기다리는 상한(넘긴 주소는 null)
THUMBNAIL_CACHE_MAX = 500        # 기억해 둘 주소 수
THUMBNAIL_CACHE_TTL_SECONDS = 600.0  # 기억 유지 시간
_MISS = object()
_thumb_cache: "OrderedDict[str, tuple]" = OrderedDict()  # 주소 → (썸네일 주소|None, 넣은 시각)
_thumb_lock = threading.Lock()
# 같은 기사의 고정 시각을 읽고 저장하는 동안 다른 고르기가 끼어들지 않게 하는 잠금(기사 키로 나눔, 이 프로세스 안에서만)
_PIN_LOCKS = tuple(threading.Lock() for _ in range(64))


def card(item: dict, article_id: str, company: dict | None = None) -> dict:
    """검색 결과 기사 하나를 문서 카드 모양으로. 회사 이름은 요청의 회사 정보(#913), 없으면 수집 설정의 짧은 이름."""
    pub = parse.item_publisher(item)
    if company is not None:
        short = company.get("short_name") or ""
    else:
        short = (parse.sources()["corps"].get(item.get("corp_code") or "") or {}).get("short", "")
    when = item.get("published_at")
    return {"id": f"news:{article_id}", "kind": "news", "company": short, "title": item["title"],
            "publisher": pub["name"] if pub else "", "date": when.astimezone(parse.KST).date().isoformat() if when else "",
            "publishedAt": when.isoformat() if when else None, "summary": item.get("description") or "",
            "figures": [], "url": item.get("url") or "", "tags": []}


def search(query: str, corp_code: str | None = None, display: int = 30, sort: str = "date", creds=None,
           fetch=naver_news._fetch, company: dict | None = None) -> list[dict]:
    """네이버 뉴스를 찾아 목록 언론사 기사만 카드로. `company`(#913, `short_name`·`name`)는 research가 회사 표에서 보낸다."""
    data = naver_news.search(query, display=display, sort=sort, creds=creds, fetch=fetch)
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    items = parse.naver_items(raw, {"corp_code": corp_code, "query": query})
    src = data.get("items") or []
    return [{**card(i, parse.url_key(i["url"]), company), "raw": src[i["raw_index"]]}
            for i in items if parse.item_publisher(i) is not None]


def pin(item: dict, corp_code: str, query: str = "", *, raw_dir: Path, fetch_page: bool = True,
        page_fetch=news_pages._fetch, allowed=news_pages._allowed, now: datetime | None = None,
        company: dict | None = None) -> dict:
    """고른 기사 원본을 저장한다. `company`(#913)가 있으면 research가 회사 표로 확인한 회사라 수집 설정에 없어도 받는다."""
    if company is None and corp_code not in parse.sources()["corps"]:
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


def thumbnails(urls, raw_dir: Path, *, fetch=news_pages._fetch, allowed=news_pages._allowed,
               workers: int = THUMBNAIL_WORKERS, deadline: float = THUMBNAIL_DEADLINE_SECONDS,
               clock=time.monotonic) -> dict:
    """기사 주소 목록 → {주소: 썸네일 주소|None}. 목록 언론사만, robots 지킴, 이미 받아 둔 페이지는 네트워크 없이 읽고
    없으면 받되 raw에 저장하지 않으며, 찾은 값은 메모리에 잠시 기억한다. 전체 제한 시간을 넘긴 주소는 None."""
    result: dict = {}
    todo: list[str] = []
    for url in dict.fromkeys(urls):  # 중복 제거, 순서 유지
        cached = _thumb_cached(url, clock)
        if cached is not _MISS:
            result[url] = cached
        elif parse.publisher_for_url(url) is None:  # 목록 밖 언론사
            result[url] = None
        else:
            todo.append(url)
    if todo:
        pool = ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo))))
        try:
            futures = {pool.submit(_thumbnail_one, u, raw_dir, fetch, allowed): u for u in todo}
            done, _ = wait(futures, timeout=max(0.0, deadline))
            for future, url in futures.items():
                image = None
                if future in done:
                    try:
                        image = future.result()
                    except Exception:  # 개별 기사 실패는 그 기사만 None
                        logger.warning("썸네일 찾기 실패: %s", url, exc_info=True)
                        image = None
                else:  # 제한 시간 초과
                    logger.info("썸네일 찾기 제한 시간 초과: %s", url)
                result[url] = image
                _thumb_remember(url, image, clock)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    return result


def _thumbnail_one(url: str, raw_dir: Path, fetch, allowed) -> str | None:
    page = news_pages.page_path(raw_dir, url)
    if page.exists():  # 이미 받아 둔 원문 페이지(네트워크 없이)
        try:
            raw = gzip.decompress(page.read_bytes())
        except (OSError, gzip.BadGzipFile):
            return None
        return _image_from(raw, _saved_content_type(raw_dir, url))
    if not allowed(url):  # robots 모름(None)·불허(False)면 받지 않는다
        return None
    try:
        status, _final, content_type, raw = fetch(url)
    except news_pages._FETCH_ERRORS + (news_pages.PageTooLarge,):
        return None
    if status != 200:
        return None
    return _image_from(raw, content_type)


def _image_from(raw: bytes, content_type: str) -> str | None:
    image = (parse.page_fields(raw, content_type) or {}).get("image_url") or ""
    return image or None


def _saved_content_type(raw_dir: Path, url: str) -> str:
    try:
        meta = json.loads(news_pages.meta_path(raw_dir, url).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return meta.get("content_type") or ""


def _thumb_cached(url: str, clock):
    now = clock()
    with _thumb_lock:
        hit = _thumb_cache.get(url)
        if hit is None:
            return _MISS
        image, at = hit
        if now - at > THUMBNAIL_CACHE_TTL_SECONDS:  # 유지 시간 지남
            _thumb_cache.pop(url, None)
            return _MISS
        _thumb_cache.move_to_end(url)
        return image


def _thumb_remember(url: str, image, clock) -> None:
    with _thumb_lock:
        _thumb_cache[url] = (image, clock())
        _thumb_cache.move_to_end(url)
        while len(_thumb_cache) > THUMBNAIL_CACHE_MAX:  # 오래된 것부터 버린다
            _thumb_cache.popitem(last=False)
