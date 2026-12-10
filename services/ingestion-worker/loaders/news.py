"""뉴스 원본을 기사 단위로 묶어 DuckDB 판의 news 스키마에 넣는다. 임베딩하지 않는다. 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from pathlib import Path

from collectors import news_pages
from parsers import news as parse

log = logging.getLogger(__name__)

SCHEMA = """
CREATE SCHEMA IF NOT EXISTS news;
CREATE TABLE IF NOT EXISTS news.article (
    article_id VARCHAR PRIMARY KEY, url VARCHAR, publisher VARCHAR NOT NULL, publisher_group VARCHAR NOT NULL,
    published_at TIMESTAMP NOT NULL, published_date DATE NOT NULL, modified_at TIMESTAMP,
    title VARCHAR NOT NULL, description VARCHAR, body_text VARCHAR, image_url VARCHAR, author VARCHAR,
    naver_link VARCHAR, google_link VARCHAR, page_file VARCHAR, page_status VARCHAR NOT NULL,
    page_title VARCHAR, page_description VARCHAR, site_name VARCHAR, canonical_url VARCHAR, final_url VARCHAR,
    content_type VARCHAR, page_sha256 VARCHAR
);
CREATE TABLE IF NOT EXISTS news.article_alias (
    alias_id VARCHAR PRIMARY KEY, article_id VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS news.article_corp (
    article_id VARCHAR NOT NULL, corp_code VARCHAR NOT NULL, queries VARCHAR NOT NULL,
    PRIMARY KEY (article_id, corp_code)
);
CREATE TABLE IF NOT EXISTS news.article_source (
    article_id VARCHAR NOT NULL, source VARCHAR NOT NULL, corp_code VARCHAR, query VARCHAR,
    raw_file VARCHAR NOT NULL, raw_index INTEGER NOT NULL, title_raw VARCHAR, description_raw VARCHAR,
    link_raw VARCHAR, pub_raw VARCHAR, source_name VARCHAR, source_url VARCHAR, collected_at TIMESTAMP
);
"""
ARTICLE_COLS = ("article_id", "url", "publisher", "publisher_group", "published_at", "published_date", "modified_at",
                "title", "description", "body_text", "image_url", "author", "naver_link", "google_link", "page_file",
                "page_status", "page_title", "page_description", "site_name", "canonical_url", "final_url",
                "content_type", "page_sha256")
SOURCE_COLS = ("article_id", "source", "corp_code", "query", "raw_file", "raw_index", "title_raw", "description_raw",
               "link_raw", "pub_raw", "source_name", "source_url", "collected_at")
RANK = {"selected": 0, "naver": 1, "seed": 2}
# 고른 기사 원본 폴더(collectors/news_live.py SELECTED_SOURCE)와 그 파일 이름인 기사 ID(주소 키, sha256 앞 16자)
SELECTED_DIR = "news_selected"
_ARTICLE_ID = re.compile(r"^[0-9a-f]{16}$")
MAX_SELECTED = 50
SOURCE_KEY = ("article_id", "source", "corp_code", "query", "link_raw", "title_raw", "pub_raw")


def _page(raw_dir: Path, url: str) -> tuple[str, dict, dict]:
    mpath = news_pages.meta_path(raw_dir, url)
    if not mpath.exists():
        return "none", {}, {}
    try:
        meta = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "failed", {}, {}
    if meta.get("status") != 200 or not news_pages.page_path(raw_dir, url).exists():
        return "disallowed" if meta.get("robots") == "disallow" else "failed", {}, meta
    try:
        fields = parse.page_fields(news_pages.read_page(raw_dir, url), meta.get("content_type") or "")
    except Exception as e:
        log.warning("원문 HTML을 읽지 못함: %s (%s)", meta.get("file"), type(e).__name__)
        return "unparsed", {}, meta
    return "saved", fields, meta


def _day_keys(name: str, tk: str, when) -> list[tuple[str, str, str]]:
    if when is None:
        return [(name, tk, "")]
    d = when.astimezone(parse.KST).date()
    return [(name, tk, x.isoformat()) for x in (d, d - timedelta(days=1), d + timedelta(days=1))]


def articles(raw_dir: Path, corp_codes: list[str] | None = None) -> tuple[list[dict], list[dict], list[dict], list[dict], dict]:
    raw_dir = Path(raw_dir)
    bad: list[str] = []
    items = [i for i in news_pages.raw_items(raw_dir, bad=bad) if corp_codes is None or i["corp_code"] in corp_codes]
    stats = {"raw_items": len(items), "unreadable_raw": bad, "outside_publishers": 0, "no_time": 0, "unresolved": 0,
             "unparsed_pages": 0}
    for i in items:
        i["url"] = news_pages.resolved_url(i, raw_dir)
        i["publisher"] = parse.publisher_for_url(i["url"]) or parse.item_publisher(i)
    items.sort(key=lambda i: (not i["url"], RANK[i["source"]]))
    by_id: dict[str, dict] = {}
    alias: dict[tuple, str] = {}
    old_ids: dict[str, str] = {}
    sources: dict[tuple, dict] = {}
    corps: dict = {}
    for i in items:
        pub = i["publisher"]
        if pub is None:
            stats["outside_publishers"] += 1
            continue
        when = i["published_at"]
        keys = _day_keys(pub["name"], parse.title_key(i["title"]), when)
        if i["url"]:
            aid = parse.url_key(i["url"])
        else:
            stats["unresolved"] += 1
            aid = next((alias[k] for k in keys if k in alias), None) or parse.text_key(*keys[0])
        alias.setdefault(keys[0], aid)
        if parse.text_key(*keys[0]) != aid:
            old_ids.setdefault(parse.text_key(*keys[0]), aid)
        a = by_id.setdefault(aid, {"article_id": aid, "url": i["url"] or None, "publisher": pub["name"],
                                   "publisher_group": pub["group"], "published_at": when, "title": i["title"],
                                   "description": i["description"] or None, "naver_link": None, "google_link": None})
        a["published_at"] = a["published_at"] or when
        a["description"] = a["description"] or i["description"] or None
        a["naver_link"] = a["naver_link"] or i["naver_link"] or None
        a["google_link"] = a["google_link"] or i["google_link"] or None
        src = {**{k: i.get(k) for k in SOURCE_COLS if k != "article_id"}, "article_id": aid,
               "collected_at": parse.utc(parse.parse_time(i.get("collected_at")))}
        skey = tuple(src[k] for k in SOURCE_KEY)
        prev = sources.get(skey)
        if prev is None or (src["collected_at"] is not None
                            and (prev["collected_at"] is None or src["collected_at"] > prev["collected_at"])):
            sources[skey] = src
        if i["corp_code"]:
            corps.setdefault((aid, i["corp_code"]), set()).add(i["query"] or "")
    out = []
    for a in by_id.values():
        status, page, meta = _page(raw_dir, a["url"]) if a["url"] else ("none", {}, {})
        stats["unparsed_pages"] += status == "unparsed"
        when = page.get("published_at") or a["published_at"]
        if when is None:
            stats["no_time"] += 1
            continue
        out.append({**a, "published_at": parse.utc(when), "published_date": when.astimezone(parse.KST).date(),
                    "modified_at": parse.utc(page.get("modified_at")), "title": a["title"] or page.get("page_title") or "",
                    "description": a["description"] or page.get("page_description") or None,
                    "body_text": page.get("body_text") or None, "image_url": page.get("image_url") or None,
                    "author": page.get("author") or None, "page_file": meta.get("file") if meta.get("status") == 200 else None,
                    "page_status": status, "page_title": page.get("page_title") or None,
                    "page_description": page.get("page_description") or None, "site_name": page.get("site_name") or None,
                    "canonical_url": page.get("canonical") or None, "final_url": meta.get("final_url"),
                    "content_type": meta.get("content_type"), "page_sha256": meta.get("sha256")})
    kept = {a["article_id"] for a in out}
    corp_rows = [{"article_id": k[0], "corp_code": k[1], "queries": json.dumps(sorted(v), ensure_ascii=False)}
                 for k, v in corps.items() if k[0] in kept]
    aliases = [{"alias_id": k, "article_id": v} for k, v in old_ids.items() if v in kept and k not in kept]
    return out, [s for s in sources.values() if s["article_id"] in kept], corp_rows, aliases, stats


def load_into(con, raw_dir: Path, corp_codes: list[str] | None = None) -> dict:
    rows, sources, corps, aliases, stats = articles(raw_dir, corp_codes)
    con.execute(SCHEMA)
    for t in ("article", "article_corp", "article_source", "article_alias"):
        con.execute(f"DELETE FROM news.{t}")
    if rows:
        con.executemany(f"INSERT INTO news.article ({', '.join(ARTICLE_COLS)}) VALUES ({', '.join('?' * len(ARTICLE_COLS))})",
                        [[r[c] for c in ARTICLE_COLS] for r in rows])
    if corps:
        con.executemany("INSERT INTO news.article_corp VALUES (?, ?, ?)", [[c["article_id"], c["corp_code"], c["queries"]] for c in corps])
    if aliases:
        con.executemany("INSERT INTO news.article_alias VALUES (?, ?)", [[a["alias_id"], a["article_id"]] for a in aliases])
    if sources:
        con.executemany(f"INSERT INTO news.article_source ({', '.join(SOURCE_COLS)}) VALUES ({', '.join('?' * len(SOURCE_COLS))})",
                        [[s[c] for c in SOURCE_COLS] for s in sources])
    return {**stats, "articles": len(rows), "with_body": sum(bool(r["body_text"]) for r in rows),
            "corp_links": len(corps), "sources": len(sources), "aliases": len(aliases)}


def load(db_path: str | Path, raw_dir: Path, corp_codes: list[str] | None = None) -> dict:
    import duckdb
    con = duckdb.connect(str(db_path))
    try:
        con.execute("BEGIN")
        stats = load_into(con, Path(raw_dir), corp_codes)
        con.execute("COMMIT")
        return stats
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def selected_articles(raw_dir: Path, article_ids: list[str], as_of: date | None = None) -> tuple[list[dict], list[str]]:
    """고른 기사(`news_selected/{기사 ID}.json`) 원본으로 판의 기사와 같은 칸을 만든다(#758). 적재 전 기사를 바로 읽을 때 쓴다.

    발행일은 `articles()`와 같은 규칙이다: 원문 페이지에서 읽은 발행 시각, 없으면 고른 원본의 네이버 `pubDate`(KST 날짜).
    적재는 같은 기사가 여러 출처로 와도 고른 원본을 1순위로 쓰므로 적재 전후로 발행일이 같다. 본문은 원문 페이지에서 읽는다.
    돌려주는 값: (기사들, 못 찾은 ID들). 고른 적 없는 ID·모양이 틀린 ID·발행일을 알 수 없는 기사·`as_of`보다 뒤인 기사는 못 찾은 것이다.
    칸 이름은 retrieval `get_news_articles`와 같다(snake_case).
    """
    raw_dir = Path(raw_dir)
    ids = list(dict.fromkeys(i.strip() for i in article_ids if isinstance(i, str) and i.strip()))[:MAX_SELECTED]
    found: list[dict] = []
    missing: list[str] = []
    for aid in ids:
        article = _selected_article(raw_dir, aid) if _ARTICLE_ID.fullmatch(aid) else None
        if article is None or (as_of is not None and article["published_date"] > as_of.isoformat()):
            missing.append(aid)
        else:
            found.append(article)
    return found, missing


def _selected_article(raw_dir: Path, aid: str) -> dict | None:
    """고른 기사 하나. 파일이 없거나 읽지 못하거나 목록 밖 언론사이거나 발행일을 알 수 없으면 None."""
    rel = f"{SELECTED_DIR}/{aid}.json"
    path = raw_dir / rel
    if not path.is_file():
        return None
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
        item = parse.selected_item(rec, rel)
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        log.warning("고른 기사 원본을 읽지 못함: %s", rel)
        return None
    url = item.get("url") or ""
    pub = parse.publisher_for_url(url) or parse.item_publisher(item)
    if not url or pub is None:
        return None
    _, page, _ = _page(raw_dir, url)
    when = page.get("published_at") or item.get("published_at")
    if when is None:
        return None
    return {
        "article_id": aid, "title": item.get("title") or page.get("page_title") or "", "publisher": pub["name"],
        "published_date": when.astimezone(parse.KST).date().isoformat(), "url": url,
        "description": item.get("description") or page.get("page_description") or None,
        "body_text": page.get("body_text") or None,
        "corp_codes": [item["corp_code"]] if item.get("corp_code") else [],
        "cite": f"[news:{aid}]", "requested_ids": [aid],
    }
