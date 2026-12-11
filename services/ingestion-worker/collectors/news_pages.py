"""뉴스 원문 쪽 원본 수집: 구글·시드 기사의 원문 주소 찾기(네이버 제목 검색), 언론사 원문 HTML 받기. 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import gzip
import hashlib
import http.client
import json
import logging
import time
import urllib.error
import urllib.request
import urllib.robotparser
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from collectors import naver_news
from parsers import news as parse

log = logging.getLogger(__name__)

PAGE_SOURCE = "news_page"
ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "data" / "raw"
MAX_LOOKUPS = 500
MAX_PAGES = 500
MAX_ATTEMPTS = 3
SLEEP_SECONDS = 0.5
TIMEOUT_SECONDS = 20
MAX_BYTES = 5 * 1024 * 1024
USER_AGENT = "Mozilla/5.0 (compatible; TelescopeNewsCollector/1.0)"


def _write(path: Path, data: bytes) -> None:
    """임시 파일에 다 쓴 뒤 최종 이름으로 옮긴다. 임시 이름은 호출마다 달라 같은 파일을 동시에 저장해도 서로의 임시 파일을
    옮기지 않는다(기사 고르기는 사용자 요청이라 겹칠 수 있다, #709). 나중에 옮긴 쪽이 최종 파일이 된다. 실패하면 임시 파일을 지운다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.part")
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


_UNREADABLE = (OSError, ValueError, KeyError)


def raw_items(raw_dir: Path, corp_code: str | None = None, bad: list | None = None,
              stock_codes: dict[str, str] | None = None) -> list[dict]:
    """뉴스 원본 항목(네이버·시드·고른 기사). `stock_codes`(종목코드 → 고유번호, #913)는 시드의 회사 찾기에 더한다."""
    out: list[dict] = []
    root = Path(raw_dir)
    for meta in sorted(root.glob(f"{naver_news.SOURCE}/*/*.meta.json")):
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
            if corp_code is None or m.get("corp_code") == corp_code:
                out += parse.naver_items((root / m["file"]).read_bytes(), m)
        except _UNREADABLE:
            log.warning("뉴스 원본을 읽지 못해 건너뜀: %s", meta)
            if bad is not None:
                bad.append(str(meta.relative_to(root)))
    for seed in sorted((root / "news_seed").glob("*.jsonl")):
        out += [i for i in parse.seed_items(seed, f"news_seed/{seed.name}", stock_codes)
                if corp_code is None or i["corp_code"] == corp_code]
    for sel in sorted((root / "news_selected").glob("*.json")):
        try:
            rec = json.loads(sel.read_text(encoding="utf-8"))
        except _UNREADABLE:
            log.warning("뉴스 원본을 읽지 못해 건너뜀: %s", sel)
            if bad is not None:
                bad.append(str(sel.relative_to(root)))
            continue
        if corp_code is None or rec.get("corp_code") == corp_code:
            out.append(parse.selected_item(rec, f"news_selected/{sel.name}"))
    return out


def resolved_url(item: dict, raw_dir: Path) -> str:
    if item.get("url"):
        return item["url"]
    path = Path(raw_dir) / naver_news.LINK_SOURCE / str(item.get("corp_code")) / f"{parse.link_key(item)}.json"
    try:
        return parse.match_lookup(path.read_bytes(), item) if path.exists() else ""
    except (OSError, ValueError, AttributeError):
        log.warning("원문 주소 찾기 결과를 읽지 못해 주소 없음으로 둠: %s", path)
        return ""


def resolve_links(corp_code: str, raw_dir: Path = RAW_DIR, max_lookups: int = MAX_LOOKUPS, creds=None,
                  fetch=naver_news._fetch, sleep: float = naver_news.SLEEP_SECONDS,
                  stock_codes: dict[str, str] | None = None) -> dict:
    stats = {"saved": 0, "exists": 0, "failed": 0, "left": 0}
    creds = creds or naver_news.credentials()
    if not creds:
        log.warning("네이버 키가 없어 원문 주소 찾기를 건너뜀: corp=%s", corp_code)
        return {"skipped": "no_credentials"}
    seen = set()
    for item in raw_items(raw_dir, corp_code, stock_codes=stock_codes):
        if item["url"] or not item["title"] or parse.item_publisher(item) is None:
            continue
        key = parse.link_key(item)
        if key in seen:
            continue
        seen.add(key)
        if stats["saved"] + stats["failed"] >= max_lookups:
            stats["left"] += 1
            continue
        try:
            got = naver_news.lookup_title(item, raw_dir, creds=creds, fetch=fetch)
        except (*_FETCH_ERRORS, naver_news.NaverNewsError) as e:
            log.warning("원문 주소 찾기 실패, 다음 실행에서 다시 찾음: %s (%s)", key, type(e).__name__)
            got = "failed"
        stats[got] += 1
        if got != "exists" and sleep:
            time.sleep(sleep)
    return stats


def page_path(raw_dir: Path, url: str) -> Path:
    return Path(raw_dir) / PAGE_SOURCE / f"{parse.url_key(url)}.html.gz"


def meta_path(raw_dir: Path, url: str) -> Path:
    return Path(raw_dir) / PAGE_SOURCE / f"{parse.url_key(url)}.meta.json"


def read_page(raw_dir: Path, url: str) -> bytes:
    return gzip.decompress(page_path(raw_dir, url).read_bytes())


_ROBOTS: dict[str, urllib.robotparser.RobotFileParser] = {}
_FETCH_ERRORS = (urllib.error.URLError, OSError, ValueError, http.client.HTTPException)


def _robots(base: str) -> urllib.robotparser.RobotFileParser | None:
    rp = urllib.robotparser.RobotFileParser(f"{base}/robots.txt")
    try:
        raw = _fetch(rp.url, check_robots=False)[3]
    except urllib.error.HTTPError as e:
        if e.code in (401, 403) or e.code >= 500:
            return None
        rp.allow_all = True
        return rp
    except _FETCH_ERRORS:
        return None
    rp.parse(raw.decode("utf-8", "replace").splitlines())
    return rp


def _allowed(url: str) -> bool | None:
    p = urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _ROBOTS:
        rp = _robots(base)
        if rp is None:
            return None
        _ROBOTS[base] = rp
    return _ROBOTS[base].can_fetch(USER_AGENT, url)


def _request_url(url: str) -> str:
    p = urlsplit(url)
    host = p.netloc if p.netloc.isascii() else p.netloc.encode("idna").decode("ascii")
    return urlunsplit((p.scheme, host, quote(p.path, safe="/%:@!$&'()*+,;=~"),
                       quote(p.query, safe="=&%+:/,;@!$'()*~?"), ""))


class RedirectBlocked(urllib.error.URLError):
    pass


class PageTooLarge(ValueError):
    pass


def _fetchable(url: str, check_robots: bool) -> bool:
    if urlsplit(url).scheme not in ("http", "https") or parse.publisher_for_url(url) is None:
        return False
    return not check_robots or _allowed(url) is True


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, check_robots: bool):
        self.check_robots = check_robots

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _fetchable(newurl, self.check_robots):
            raise RedirectBlocked(newurl)
        return super().redirect_request(req, fp, code, msg, headers, _request_url(newurl))


_OPENERS = {c: urllib.request.build_opener(_Redirects(c)) for c in (True, False)}


def _fetch(url: str, check_robots: bool = True) -> tuple[int, str, str, bytes]:
    req = urllib.request.Request(_request_url(url), headers={"User-Agent": USER_AGENT})
    with _OPENERS[check_robots].open(req, timeout=TIMEOUT_SECONDS) as r:
        raw = r.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise PageTooLarge(url)
        return r.status, r.geturl(), r.headers.get("Content-Type", ""), raw


def _old(raw_dir: Path, url: str) -> dict:
    m = meta_path(raw_dir, url)
    return json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}


def _settled(old: dict) -> bool:
    return old.get("status") == 200 or old.get("attempts", 0) >= MAX_ATTEMPTS or old.get("robots") == "disallow"


def fetch_page(url: str, raw_dir: Path = RAW_DIR, fetch=_fetch, allowed=_allowed, now: datetime | None = None) -> str:
    path = page_path(raw_dir, url)
    mpath = meta_path(raw_dir, url)
    old = _old(raw_dir, url)
    if _settled(old):
        return "exists"
    meta = {"source": PAGE_SOURCE, "url": url, "attempts": old.get("attempts", 0) + 1,
            "collected_at": (now or datetime.now(timezone.utc)).isoformat(), "file": f"{PAGE_SOURCE}/{path.name}"}
    ok = allowed(url)
    if ok is None:
        meta.update(status=None, error="robots_unavailable")
        _write(mpath, json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
        return "failed"
    if not ok:
        meta.update(status=None, robots="disallow")
        _write(mpath, json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
        return "disallowed"
    try:
        status, final, ctype, raw = fetch(url)
    except urllib.error.HTTPError as e:
        meta.update(status=e.code, error="HTTPError")
        _write(mpath, json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
        return "failed"
    except _FETCH_ERRORS as e:
        meta.update(status=None, error=type(e).__name__)
        _write(mpath, json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
        return "failed"
    _write(path, gzip.compress(raw))
    meta.update(status=status, final_url=final, content_type=ctype, sha256=hashlib.sha256(raw).hexdigest(),
                encoding="gzip")
    _write(mpath, json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
    return "saved"


def fetch_pages(corp_code: str, raw_dir: Path = RAW_DIR, max_pages: int = MAX_PAGES, fetch=_fetch, allowed=_allowed,
                sleep: float = SLEEP_SECONDS, stock_codes: dict[str, str] | None = None) -> dict:
    stats = {"saved": 0, "exists": 0, "failed": 0, "disallowed": 0, "left": 0}
    _ROBOTS.clear()
    urls = []
    for item in raw_items(raw_dir, corp_code, stock_codes=stock_codes):
        url = resolved_url(item, raw_dir)
        if url and parse.publisher_for_url(url) is not None:
            urls.append(url)
    for url in dict.fromkeys(urls):
        if stats["saved"] + stats["failed"] >= max_pages and not _settled(_old(raw_dir, url)):
            stats["left"] += 1
            continue
        got = fetch_page(url, raw_dir, fetch=fetch, allowed=allowed)
        stats[got] += 1
        if got in ("saved", "failed") and sleep:
            time.sleep(sleep)
    return stats
