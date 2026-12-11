"""뉴스 원본(네이버 API HUB 응답·구글 뉴스 RSS·과거 시드·원문 HTML) 파서. 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

KST = timezone(timedelta(hours=9))
SOURCES_FILE = Path(__file__).resolve().parents[1] / "collectors" / "news_sources.json"

_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"<(?:br|/?p|/?div|/?li)\b[^>]*>", re.I)
_CHARSET = re.compile(rb"charset=[\"']?([A-Za-z0-9_\-]+)", re.I)
_WS = re.compile(r"\s+")
_TITLE_KEY = re.compile(r"[\W_]+", re.U)
_NOISE_TAGS = ("script", "style", "noscript", "iframe", "button")
_LAYOUT_TAGS = ("nav", "header", "footer", "aside")


@lru_cache(maxsize=4)
def sources(path: str | None = None) -> dict:
    return json.loads(Path(path or SOURCES_FILE).read_text(encoding="utf-8"))


def corp_queries(corp_code: str) -> list[str]:
    return list((sources()["corps"].get(corp_code) or {}).get("queries") or [])


def stock_to_corp(extra: dict[str, str] | None = None) -> dict[str, str]:
    """종목코드 → 고유번호. 수집 설정의 회사에 `extra`(적재 요청의 회사, #913)를 더한다. 같은 종목코드면 `extra`가 이긴다."""
    return {**{c["stock_code"]: k for k, c in sources()["corps"].items() if c.get("stock_code")}, **(extra or {})}


def _domain_table() -> list[tuple[str, dict]]:
    rows = [(d.lower(), p) for p in sources()["publishers"] for d in p["domains"]]
    return sorted(rows, key=lambda r: -len(r[0]))


def _host(url: str | None) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def excluded_url(url: str | None) -> bool:
    host = _host(url)
    return bool(host) and any(host == d or host.endswith("." + d) for d in sources().get("exclude_domains") or [])


def publisher_for_url(url: str | None) -> dict | None:
    host = _host(url)
    if not host or excluded_url(url):
        return None
    for domain, pub in _domain_table():
        if host == domain or host.endswith("." + domain):
            return pub
    return None


def publisher_for_name(name: str | None) -> dict | None:
    key = _WS.sub("", name or "").lower()
    if not key:
        return None
    for pub in sources()["publishers"]:
        if key in {_WS.sub("", n).lower() for n in [pub["name"], *pub["aliases"]]}:
            return pub
    return None


def group_domains(group: str) -> list[str]:
    return [d for p in sources()["publishers"] if p["group"] == group for d in p["domains"]]


def clean(fragment: str | None) -> str:
    text = html.unescape(fragment or "")
    return _WS.sub(" ", html.unescape(_TAG.sub("", _BREAK.sub(" ", text)))).strip()


def title_key(title: str | None) -> str:
    return _TITLE_KEY.sub("", clean(title).replace("‘", "").replace("’", "").replace("“", "").replace("”", "")).lower()


def parse_time(raw: str | None) -> datetime | None:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        dt = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        dt = None
    if dt is None:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            m = re.match(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?", s)
            if not m:
                return None
            y, mo, d, h, mi, se = (int(x) if x else 0 for x in m.groups())
            try:
                dt = datetime(y, mo, d, h, mi, se)
            except ValueError:
                return None
    return dt.replace(tzinfo=KST) if dt.tzinfo is None else dt


def parse_exact_time(raw) -> datetime | None:
    s = raw.strip() if isinstance(raw, str) else ""
    try:
        dt = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt if dt is not None and dt.tzinfo is not None and ":" in s else None


def utc(dt: datetime | None) -> datetime | None:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt else None


def normalize_url(url: str | None) -> str:
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        return ""
    p = urlsplit(u)
    host = (p.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith("utm_")])
    return urlunsplit(("https", host, p.path.rstrip("/") or "/", query, ""))


def url_key(url: str | None) -> str:
    n = normalize_url(url)
    return hashlib.sha256(n.encode("utf-8")).hexdigest()[:16] if n else ""


def text_key(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]


def naver_items(raw: bytes, meta: dict) -> list[dict]:
    data = json.loads(raw)
    out = []
    for i, it in enumerate(data.get("items") or []):
        url = it.get("originallink") or it.get("link") or ""
        out.append({
            "source": "naver", "corp_code": meta.get("corp_code"), "query": meta.get("query"),
            "raw_file": meta.get("file"), "raw_index": i, "collected_at": meta.get("collected_at"),
            "title_raw": it.get("title") or "", "description_raw": it.get("description") or "",
            "link_raw": it.get("link") or "", "pub_raw": it.get("pubDate") or "",
            "title": clean(it.get("title")), "description": clean(it.get("description")),
            "url": url, "naver_link": it.get("link") or "", "google_link": "", "source_name": "", "source_url": "",
            "published_at": parse_time(it.get("pubDate")),
        })
    return out


def seed_items(path: Path, rel: str, stock_codes: dict[str, str] | None = None) -> list[dict]:
    """시드 원본(jsonl)의 기사. 고유번호가 없는 줄은 종목코드로 회사를 찾는다(`stock_codes`는 적재 요청의 회사, #913)."""
    corp_of = stock_to_corp(stock_codes)
    out = []
    with Path(path).open(encoding="utf-8") as f:
        for i, line in enumerate(f):
            try:
                row = json.loads(line) if line.strip() else None
            except ValueError:
                row = None
            if not isinstance(row, dict):
                continue
            corp = row.get("corp_code") or corp_of.get(str(row.get("stock_code") or row.get("item_code") or ""))
            if not corp:
                continue
            name = (row.get("source") or "").strip()
            title_raw = row.get("title") or ""
            title = clean(title_raw)
            if name and title.endswith(f" - {name}"):
                title = title[: -len(name) - 3].rstrip()
            out.append({
                "source": "seed", "corp_code": corp, "query": row.get("stock_name") or row.get("item_name") or "",
                "raw_file": rel, "raw_index": i, "collected_at": None,
                "title_raw": title_raw, "description_raw": "", "link_raw": row.get("link") or "",
                "pub_raw": row.get("pub_date") or "", "title": title, "description": "", "url": "",
                "naver_link": "", "google_link": row.get("link") or "", "source_name": name,
                "source_url": row.get("source_url") or "", "published_at": parse_time(row.get("pub_date")),
            })
    return out


def selected_item(record: dict, rel: str) -> dict:
    it = record.get("item") or {}
    url = it.get("originallink") or it.get("url") or it.get("link") or ""
    when = it.get("pubDate") or it.get("publishedAt") or ""
    desc = it.get("description") or it.get("summary") or ""
    return {
        "source": "selected", "corp_code": record.get("corp_code"), "query": record.get("query") or "",
        "raw_file": rel, "raw_index": 0, "collected_at": record.get("collected_at"),
        "title_raw": it.get("title") or "", "description_raw": desc,
        "link_raw": it.get("link") or "", "pub_raw": when,
        "title": clean(it.get("title")), "description": clean(desc), "url": url,
        "naver_link": it.get("link") or "", "google_link": "", "source_name": "", "source_url": "",
        "published_at": parse_time(when), "fixed_at": parse_time(record.get("published_at")),
    }


def item_publisher(item: dict) -> dict | None:
    if excluded_url(item.get("url")) or excluded_url(item.get("source_url")):
        return None
    return (publisher_for_url(item.get("url")) or publisher_for_url(item.get("source_url"))
            or publisher_for_name(item.get("source_name")))


def link_key(item: dict) -> str:
    return text_key(item.get("google_link") or "", item.get("title") or "")


def match_lookup(raw: bytes, item: dict, days: int = 2) -> str:
    pub = item_publisher(item)
    want = title_key(item.get("title"))
    when = item.get("published_at")
    for it in json.loads(raw).get("items") or []:
        url = it.get("originallink") or ""
        if title_key(it.get("title")) != want or not url:
            continue
        if pub is not None and publisher_for_url(url) is not pub:
            continue
        got = parse_time(it.get("pubDate"))
        if when and got and abs((got - when).total_seconds()) > days * 86400:
            continue
        return url
    return ""


def _metas(doc, *names: str) -> list[str]:
    out = []
    for n in names:
        out += [v.strip() for v in doc.xpath("//meta[@property=$n or @name=$n or @itemprop=$n]/@content", n=n) if v.strip()]
    return out


def _meta(doc, *names: str) -> str:
    return next(iter(_metas(doc, *names)), "")


def _first_time(*raws) -> datetime | None:
    return next((t for t in map(parse_exact_time, raws) if t is not None), None)


def _ld_objects(doc) -> list[dict]:
    out = []
    for s in doc.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            j = json.loads(s)
        except ValueError:
            continue
        for o in j if isinstance(j, list) else [j]:
            if isinstance(o, dict):
                out.append(o)
                out.extend(x for x in o.get("@graph") or [] if isinstance(x, dict))
    return out


def _text(el) -> str:
    parts = [t.strip() for t in el.itertext() if t.strip()]
    return "\n".join(parts)


def _own_text(el) -> int:
    n = len((el.text or "").strip())
    for c in el:
        n += len((c.tail or "").strip())
        if c.tag in ("p", "br", "span", "b", "strong", "em", "a"):
            n += len(" ".join(t.strip() for t in c.itertext() if t.strip())) if c.tag == "p" else len((c.text or "").strip())
    return n


def _body(doc) -> str:
    for el in doc.xpath("//" + " | //".join(_NOISE_TAGS)):
        el.drop_tree()
    marked = doc.xpath('//*[@itemprop="articleBody"]')
    if not marked:
        for el in doc.xpath("//" + " | //".join(_LAYOUT_TAGS)):
            el.drop_tree()
    pool = marked or doc.xpath("//article | //div | //section | //td")
    best = max(pool, key=_own_text, default=None)
    return _text(best) if best is not None else ""


def decode(raw: bytes, content_type: str = "") -> str:
    found = _CHARSET.search(content_type.encode("latin-1", "ignore")) or _CHARSET.search(raw[:4096])
    names = [found.group(1).decode("ascii", "ignore")] if found else []
    for name in [*names, "utf-8", "cp949"]:
        try:
            return raw.decode("cp949" if name.lower().replace("-", "") in ("euckr", "ksc5601") else name)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def _ld_image(value, depth: int = 0) -> str:
    """JSON-LD `image`를 주소 글자 하나로 정리한다. 글자 · 목록(첫 항목) · 객체(`url`, 그 안의 목록도)를 받고, 그 밖의 모양이면
    빈 글자다. 적재 열(`image_url VARCHAR`)과 고른 기사 읽기(#777)가 같은 글자를 받게 한다."""
    if depth > 3:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return _ld_image(value[0], depth + 1) if value else ""
    if isinstance(value, dict):
        return _ld_image(value.get("url"), depth + 1)
    return ""


def page_fields(raw: bytes, content_type: str = "") -> dict:
    import lxml.html
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", decode(raw, content_type))
    if not text.strip():
        return {}
    doc = lxml.html.document_fromstring(text)
    ld = next((o for o in _ld_objects(doc) if o.get("articleBody") or o.get("datePublished")), {})
    author = ld.get("author")
    if isinstance(author, list):
        author = ", ".join(str((a.get("name") if isinstance(a, dict) else a) or "") for a in author)
    elif isinstance(author, dict):
        author = author.get("name") or ""
    image = _ld_image(ld.get("image"))
    return {
        "page_title": _meta(doc, "og:title", "twitter:title") or clean((doc.xpath("//title/text()") or [""])[0]),
        "page_description": _meta(doc, "og:description", "description"),
        "site_name": _meta(doc, "og:site_name"),
        "canonical": (doc.xpath('//link[@rel="canonical"]/@href') or [_meta(doc, "og:url")])[0],
        "image_url": _meta(doc, "og:image", "twitter:image") or (image or ""),
        "author": _meta(doc, "article:author", "author", "dable:author") or (author or ""),
        "published_at": _first_time(*_metas(doc, "article:published_time", "datePublished", "pubdate"), ld.get("datePublished")),
        "modified_at": _first_time(*_metas(doc, "article:modified_time", "dateModified"), ld.get("dateModified")),
        "body_text": (ld.get("articleBody") or "").strip() or _body(doc),
    }
